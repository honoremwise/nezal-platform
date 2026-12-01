"""Payroll arithmetic for each country a pay group can follow.

Rwanda (amounts in RWF), sources checked November 2026:
- PAYE bands: Rwanda Revenue Authority, "Calculate your Employment tax (PAYE)".
- Pension 6% + 6% from 1 January 2025, rising by 1% + 1% each 1 January from 2027 to 10% + 10% in 2030:
  Presidential Order No 086/01 of 13 December 2024 (EY Global Tax News; PwC Worldwide Tax Summaries).
- Maternity 0.3% + 0.3%, occupational hazards 2% (employer), CBHI 0.5% of net pay (employee):
  PwC Worldwide Tax Summaries, Rwanda, Other taxes, and its sample calculation.

United States (amounts in cents), federal rules only, sources checked November 2026:
- Federal income tax withholding: IRS Publication 15-T (2026), Worksheet 1A, annual percentage method
  for Form W-4 2020 or later.
- Social Security 6.2% + 6.2% up to $184,500 a year; Medicare 1.45% + 1.45%; Additional Medicare 0.9%
  (employee) on wages over $200,000 in the year; FUTA 0.6% on the first $7,000 (SSA, IRS).
- State and local taxes are not worked out.

Rates change by law, so Nezal super admins keep them in the account service (Admin > Payroll rates)
and this service reads them from there. Each payslip keeps the rates it was worked out with, so a
closed period never changes.
"""

import time
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx

from .config import get_settings

# Used only when Nezal's account service cannot be reached and has never answered since start-up.
# The rates themselves are set by Nezal super admins (Account > Admin > Payroll rates).
BUILT_IN_BANDS = [[60_000, "0"], [100_000, "0.10"], [200_000, "0.20"], [None, "0.30"]]
BUILT_IN: list[dict] = [
    {"starts_on": f"{year}-01-01", "paye_bands": BUILT_IN_BANDS, "pension_ee": p, "pension_er": p,
     "maternity_ee": "0.003", "maternity_er": "0.003", "hazards": "0.02", "cbhi": "0.005"}
    for year, p in ((2025, "0.06"), (2027, "0.07"), (2028, "0.08"), (2029, "0.09"), (2030, "0.10"))
]
RATE_KEYS = ("pension_ee", "pension_er", "maternity_ee", "maternity_er", "hazards", "cbhi")
US_PCT = ("ss_rate", "medicare_rate", "addl_medicare_rate", "futa_rate")
US_USD = ("ss_wage_base", "addl_medicare_threshold", "futa_wage_base")
BUILT_IN_US: list[dict] = [{"starts_on": "2026-01-01", "rules": {
    "ss_rate": "0.062", "ss_wage_base": 184500, "medicare_rate": "0.0145", "addl_medicare_rate": "0.009",
    "addl_medicare_threshold": 200000, "futa_rate": "0.006", "futa_wage_base": 7000,
    "line_1g": {"married": 12900, "other": 8600},
    "brackets": {
        "standard": {
            "married": [[0, "0"], [19300, "0.10"], [44100, "0.12"], [120100, "0.22"], [230700, "0.24"],
                        [422850, "0.32"], [531750, "0.35"], [788000, "0.37"]],
            "single": [[0, "0"], [7500, "0.10"], [19900, "0.12"], [57900, "0.22"], [113200, "0.24"],
                       [209275, "0.32"], [263725, "0.35"], [648100, "0.37"]],
            "head": [[0, "0"], [15550, "0.10"], [33250, "0.12"], [83000, "0.22"], [121250, "0.24"],
                     [217300, "0.32"], [271750, "0.35"], [656150, "0.37"]]},
        "step2": {
            "married": [[0, "0"], [16100, "0.10"], [28500, "0.12"], [66500, "0.22"], [121800, "0.24"],
                        [217875, "0.32"], [272325, "0.35"], [400450, "0.37"]],
            "single": [[0, "0"], [8050, "0.10"], [14250, "0.12"], [33250, "0.22"], [60900, "0.24"],
                       [108938, "0.32"], [136163, "0.35"], [328350, "0.37"]],
            "head": [[0, "0"], [12075, "0.10"], [20925, "0.12"], [45800, "0.22"], [64925, "0.24"],
                     [112950, "0.32"], [140175, "0.35"], [332375, "0.37"]]}}}}]

# What each country a pay group can follow needs.
COUNTRIES = {
    "RW": {"currency": "RWF", "decimals": 0, "frequencies": ("monthly",)},
    "US": {"currency": "USD", "decimals": 2, "frequencies": ("weekly", "biweekly", "semimonthly", "monthly")},
}
PERIODS_PER_YEAR = {"weekly": 52, "biweekly": 26, "semimonthly": 24, "monthly": 12}
CACHE_SECONDS = 300
_cache: dict[str, dict] = {}


def _check(country: str, sets: list[dict]) -> None:
    """Refuse anything malformed rather than paying people with it."""
    if not sets:
        raise ValueError("no payroll rates")
    for s in sets:
        date.fromisoformat(s["starts_on"])
        if country == "RW":
            for key in RATE_KEYS:
                Decimal(s[key])
            assert s["paye_bands"] and s["paye_bands"][-1][0] is None
        else:
            rules = s["rules"]
            for key in US_PCT:
                Decimal(rules[key])
            for key in US_USD:
                int(rules[key])
            for schedule in ("standard", "step2"):
                for status in ("married", "single", "head"):
                    rows = rules["brackets"][schedule][status]
                    assert rows and rows[0][0] == 0
                    for _over, rate in rows:
                        Decimal(rate)
            int(rules["line_1g"]["married"]), int(rules["line_1g"]["other"])


def _fetch(country: str = "RW") -> list[dict]:
    settings = get_settings()
    answer = httpx.get(f"{settings.identity_internal_url}/api/payroll-rates", params={"country": country}, timeout=3)
    answer.raise_for_status()
    sets = answer.json()["sets"]
    _check(country, sets)
    return sets


def rate_sets(country: str = "RW") -> tuple[list[dict], str]:
    """The rate sets and where they came from: 'platform' or 'built-in'."""
    now = time.monotonic()
    cache = _cache.setdefault(country, {"sets": None, "at": 0.0})
    if cache["sets"] is None or now - cache["at"] > CACHE_SECONDS:
        try:
            cache["sets"], cache["at"] = _fetch(country), now
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AssertionError, InvalidOperation):
            cache["at"] = now  # try again later; keep the last good answer meanwhile
    if cache["sets"] is None:
        return (BUILT_IN if country == "RW" else BUILT_IN_US), "built-in"
    return cache["sets"], "platform"


def _fetch_scales(country: str) -> list[dict]:
    settings = get_settings()
    answer = httpx.get(f"{settings.identity_internal_url}/api/salary-scales", params={"country": country}, timeout=3)
    answer.raise_for_status()
    scales = answer.json()["scales"]
    for s in scales:
        str(s["id"]), str(s["name"]), bool(s["is_active"])
        for lv in s["levels"]:
            assert str(lv["level"]) and int(lv["index"]) > 0
    return scales


def salary_scales(country: str = "RW") -> list[dict] | None:
    """The salary scales Nezal super admins keep for a country; None when the platform has never answered."""
    now = time.monotonic()
    cache = _cache.setdefault(f"scales:{country}", {"sets": None, "at": 0.0})
    if cache["sets"] is None or now - cache["at"] > CACHE_SECONDS:
        try:
            cache["sets"], cache["at"] = _fetch_scales(country), now
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AssertionError):
            cache["at"] = now  # try again later; keep the last good answer meanwhile
    return cache["sets"]


def scale_level(country: str, scale_id: str, level: str) -> tuple[dict, dict] | None:
    """The scale and its level, or None (not found, or the platform cannot be reached)."""
    for scale in salary_scales(country) or []:
        if scale["id"] == scale_id:
            for lv in scale["levels"]:
                if lv["level"] == level:
                    return scale, lv
    return None


def company_scale(db, org_id, scale_id: str):
    """The company's own scale with this id, or None (a Nezal scale, or not found)."""
    import uuid as _uuid
    from sqlalchemy import select
    from .models import CompanyScale
    try:
        key = _uuid.UUID(str(scale_id))
    except ValueError:
        return None
    return db.scalar(select(CompanyScale).where(CompanyScale.id == key, CompanyScale.org_id == org_id))


def company_scales(db, org_id, country: str | None = None) -> list[dict]:
    """The company's own scales (as dicts shaped like Nezal's), optionally for one country."""
    from sqlalchemy import select
    from .models import CompanyScale
    query = select(CompanyScale).where(CompanyScale.org_id == org_id)
    if country:
        query = query.where(CompanyScale.country == country)
    return [s.as_dict() for s in db.scalars(query.order_by(CompanyScale.name))]


def find_level(db, org_id, country: str, scale_id: str, level: str) -> tuple[dict, dict] | None:
    """The scale (the company's own, else Nezal's) and its level, or None."""
    own = company_scale(db, org_id, scale_id)
    if own is not None:
        scale = own.as_dict()
        for lv in scale["levels"]:
            if lv["level"] == level:
                return scale, lv
        return None
    return scale_level(country, scale_id, level)


def index_value_of(own: dict[str, dict], scale_id: str) -> int | None:
    """The company's index value on this scale (pay of one index point), if it set one."""
    return (own.get(scale_id) or {}).get("value") or None


def level_salary(own: dict[str, dict], scale_id: str, level: str, index: int | None) -> int | None:
    """What the company pays for this level: the index x its index value. A scale without an index value yet
    keeps the salary typed for the level before index values came back, if there is one."""
    value = index_value_of(own, scale_id)
    if value and index:
        return int(index) * value
    return ((own.get(scale_id) or {}).get("levels") or {}).get(level) or None


def follow_scale(position, own: dict[str, dict]) -> bool:
    """Bring a position up to date: the platform's scale name and level index, and the index x the company's
    index value. True if anything changed (contracts that follow the level are paid the new amount). When the
    platform cannot be reached, or the level is gone, the copies kept on the position stay."""
    if not position.scale_id or not position.level:
        return False
    from sqlalchemy.orm import object_session
    db = object_session(position)
    if db is not None:
        found = find_level(db, position.org_id, position.pay_group.country, position.scale_id, position.level)
    else:
        found = scale_level(position.pay_group.country, position.scale_id, position.level)
    name, index = (position.scale_name, position.index) if found is None else (found[0]["name"][:120], int(found[1]["index"]))
    value = index_value_of(own, position.scale_id)
    salary = level_salary(own, position.scale_id, position.level, index) or position.scale_salary
    now = (name, index, value, salary)
    if (position.scale_name, position.index, position.index_value, position.scale_salary) == now:
        return False
    position.scale_name, position.index, position.index_value, position.scale_salary = now
    return True


def rates_for(day: date, sets: list[dict] | None = None, country: str = "RW") -> dict:
    """The rates in force on this day (the period's pay date)."""
    source = "given"
    if sets is None:
        sets, source = rate_sets(country)
    ordered = sorted(sets, key=lambda s: s["starts_on"])
    chosen = ordered[0]
    for s in ordered:
        if date.fromisoformat(s["starts_on"]) <= day:
            chosen = s
    if country == "RW":
        rates = {key: str(chosen[key]) for key in RATE_KEYS}
        rates["paye_bands"] = [[upper, str(rate)] for upper, rate in chosen["paye_bands"]]
    else:
        rates = {"rules": chosen["rules"]}
    rates["country"], rates["starts_on"], rates["source"] = country, chosen["starts_on"], source
    return rates


def rwf(amount: Decimal) -> int:
    """Whole francs, halves rounded up."""
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def paye(taxable: int, bands: list | None = None) -> int:
    tax, lower = Decimal(0), 0
    for upper, rate in bands or BUILT_IN_BANDS:
        top = taxable if upper is None else min(taxable, upper)
        if top > lower:
            tax += (top - lower) * Decimal(str(rate))
        if upper is None or taxable <= upper:
            break
        lower = upper
    return rwf(tax)


@dataclass
class Pay:
    gross: int
    taxable: int
    paye: int
    pension_ee: int
    pension_er: int
    maternity_ee: int
    maternity_er: int
    hazards_er: int
    cbhi: int
    other_deductions: int
    net: int
    employer_cost: int
    taxes_ee: int = 0
    taxes_er: int = 0
    lines: list = field(default_factory=list)


def _earnings(basic: int, transport: int, housing: int, other_allowances: int, overtime: int) -> list[dict]:
    lines = [{"code": "basic", "kind": "earning", "amount": basic}]
    for code, amount in (("transport", transport), ("housing", housing), ("other_allowances", other_allowances),
                         ("overtime", overtime)):
        if amount:
            lines.append({"code": code, "kind": "earning", "amount": amount})
    return lines


@dataclass
class Extras:
    """The pay group's own charges, already worked out for this payslip (see items_for)."""
    taxable: int = 0     # earnings counted in every tax and contribution base
    exempt: int = 0      # earnings outside every base
    pre_tax: int = 0     # deductions taken before income tax
    contributions: int = 0  # deductions like medical insurance, taken before CBHI (Rwanda)
    deductions: int = 0  # withheld from net pay (loans, advances, other withholdings)
    employer: int = 0    # employer contributions
    outside_social: int = 0  # taxable earnings left out of maternity and occupational hazards (transport)
    lines: list = field(default_factory=list)


def work_out(basic: int, transport: int, housing: int, other_allowances: int, other_deductions: int,
             rates: dict, overtime: int = 0, extras: Extras | None = None) -> Pay:
    """Rwanda: one employee's month. All cash pay is taxable; maternity leaves out the transport allowance."""
    x = extras or Extras()
    # Payslips made before rates came from the platform have one "maternity" rate for both sides.
    r = {k: Decimal(str(rates.get(k, rates.get("maternity")))) for k in RATE_KEYS}
    gross = basic + transport + housing + other_allowances + overtime + x.taxable + x.exempt
    base = gross - x.exempt
    tax = paye(max(base - x.pre_tax, 0), rates.get("paye_bands"))
    pension_ee, pension_er = rwf(base * r["pension_ee"]), rwf(base * r["pension_er"])
    # Maternity and occupational hazards leave out transport (as on IPPIS payslips).
    maternity_base = base - transport - x.outside_social
    maternity_ee, maternity_er = rwf(maternity_base * r["maternity_ee"]), rwf(maternity_base * r["maternity_er"])
    hazards = rwf(maternity_base * r["hazards"])
    # CBHI: 0.5% of what is left after PAYE, pension, maternity and contributions such as medical insurance.
    before_cbhi = gross - tax - pension_ee - maternity_ee - x.pre_tax - x.contributions
    cbhi = rwf(max(before_cbhi, 0) * r["cbhi"])
    net = before_cbhi - cbhi - other_deductions - x.deductions
    earn = [line for line in x.lines if line["kind"] == "earning"]
    rest = [line for line in x.lines if line["kind"] != "earning"]
    lines = _earnings(basic, transport, housing, other_allowances, overtime) + earn + [
        {"code": "paye", "kind": "tax", "amount": tax, "base": max(base - x.pre_tax, 0)},
        {"code": "pension", "kind": "tax", "amount": pension_ee, "rate": str(r["pension_ee"]), "base": base},
        {"code": "maternity", "kind": "tax", "amount": maternity_ee, "rate": str(r["maternity_ee"]), "base": maternity_base},
        {"code": "cbhi", "kind": "tax", "amount": cbhi, "rate": str(r["cbhi"]), "base": max(before_cbhi, 0)},
        {"code": "other_deductions", "kind": "deduction", "amount": other_deductions, "stage": "withholding"},
        {"code": "pension_er", "kind": "employer", "amount": pension_er, "rate": str(r["pension_er"]), "base": base},
        {"code": "maternity_er", "kind": "employer", "amount": maternity_er, "rate": str(r["maternity_er"]), "base": maternity_base},
        {"code": "hazards", "kind": "employer", "amount": hazards, "rate": str(r["hazards"]), "base": maternity_base},
    ] + rest
    return Pay(gross=gross, taxable=base, paye=tax, pension_ee=pension_ee, pension_er=pension_er,
               maternity_ee=maternity_ee, maternity_er=maternity_er, hazards_er=hazards, cbhi=cbhi,
               other_deductions=other_deductions + x.pre_tax + x.contributions + x.deductions, net=net,
               employer_cost=gross + pension_er + maternity_er + hazards + x.employer,
               taxes_ee=tax + pension_ee + maternity_ee + cbhi, taxes_er=pension_er + maternity_er + hazards + x.employer,
               lines=lines)


# ---------- United States (federal) ----------

@dataclass
class W4:
    """Form W-4 (2020 or later). Money in cents: credits, other income and deductions a year; extra a pay period."""
    filing_status: str = "single"  # single (or married filing separately), married (jointly), head (of household)
    step2: bool = False
    credits: int = 0
    other_income: int = 0
    deductions: int = 0
    extra: int = 0


def cents(amount: Decimal) -> int:
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def federal_withholding(wages: int, periods: int, w4: W4, rules: dict) -> int:
    """Pub 15-T Worksheet 1A (annual percentage method). Wages and the result in cents."""
    dollars = Decimal(wages) / 100
    annual = dollars * periods + Decimal(w4.other_income) / 100                            # 1c + 1d = 1e
    status = w4.filing_status if w4.filing_status in ("single", "married", "head") else "single"
    line_1g = 0 if w4.step2 else rules["line_1g"]["married" if status == "married" else "other"]
    adjusted = max(annual - (Decimal(w4.deductions) / 100 + Decimal(line_1g)), Decimal(0))  # 1i
    table = rules["brackets"]["step2" if w4.step2 else "standard"][status]
    tentative = Decimal(0)
    for i, (over, rate) in enumerate(table):
        top = Decimal(table[i + 1][0]) if i + 1 < len(table) else None
        if adjusted <= over:
            break
        upper = adjusted if top is None else min(adjusted, top)
        tentative += (upper - Decimal(over)) * Decimal(str(rate))                       # 2c-2g
    per_period = tentative / periods                                                    # 2h
    per_period = max(per_period - Decimal(w4.credits) / 100 / periods, Decimal(0))      # 3a-3c
    return cents(per_period * 100) + w4.extra                                           # 4a-4b


def work_out_us(basic: int, transport: int, housing: int, other_allowances: int, other_deductions: int,
                rates: dict, overtime: int = 0, *, periods: int, w4: W4, ytd: int = 0, extras: Extras | None = None) -> Pay:
    """One employee's pay period, federal rules. All amounts in cents; ytd = wages paid earlier this calendar year."""
    x = extras or Extras()
    rules = rates["rules"]
    gross = basic + transport + housing + other_allowances + overtime + x.taxable + x.exempt
    wages = gross - x.exempt  # Social Security, Medicare and FUTA wages
    fit = federal_withholding(max(wages - x.pre_tax, 0), periods, w4, rules)
    ss_left = max(rules["ss_wage_base"] * 100 - ytd, 0)
    ss_wages = min(wages, ss_left)
    ss_rate, medicare_rate = Decimal(str(rules["ss_rate"])), Decimal(str(rules["medicare_rate"]))
    ss_ee = ss_er = cents(ss_wages * ss_rate)
    medicare_ee = medicare_er = cents(wages * medicare_rate)
    threshold = rules["addl_medicare_threshold"] * 100
    addl_wages = max(ytd + wages - threshold, 0) - max(ytd - threshold, 0)
    addl = cents(addl_wages * Decimal(str(rules["addl_medicare_rate"])))
    futa_wages = min(wages, max(rules["futa_wage_base"] * 100 - ytd, 0))
    futa = cents(futa_wages * Decimal(str(rules["futa_rate"])))
    taxes_ee = fit + ss_ee + medicare_ee + addl
    net = gross - taxes_ee - other_deductions - x.pre_tax - x.contributions - x.deductions
    earn = [line for line in x.lines if line["kind"] == "earning"]
    rest = [line for line in x.lines if line["kind"] != "earning"]
    lines = _earnings(basic, transport, housing, other_allowances, overtime) + earn + [
        {"code": "federal_income_tax", "kind": "tax", "amount": fit, "base": max(wages - x.pre_tax, 0)},
        {"code": "social_security", "kind": "tax", "amount": ss_ee, "rate": str(ss_rate), "base": ss_wages},
        {"code": "medicare", "kind": "tax", "amount": medicare_ee, "rate": str(medicare_rate), "base": wages},
    ]
    if addl:
        lines.append({"code": "additional_medicare", "kind": "tax", "amount": addl,
                      "rate": str(rules["addl_medicare_rate"]), "base": addl_wages})
    lines += [
        {"code": "other_deductions", "kind": "deduction", "amount": other_deductions, "stage": "withholding"},
        {"code": "social_security_er", "kind": "employer", "amount": ss_er, "rate": str(ss_rate), "base": ss_wages},
        {"code": "medicare_er", "kind": "employer", "amount": medicare_er, "rate": str(medicare_rate), "base": wages},
        {"code": "futa", "kind": "employer", "amount": futa, "rate": str(rules["futa_rate"]), "base": futa_wages},
    ] + rest
    return Pay(gross=gross, taxable=wages, paye=0, pension_ee=0, pension_er=0, maternity_ee=0, maternity_er=0,
               hazards_er=0, cbhi=0, other_deductions=other_deductions + x.pre_tax + x.contributions + x.deductions, net=net,
               employer_cost=gross + ss_er + medicare_er + futa + x.employer,
               taxes_ee=taxes_ee, taxes_er=ss_er + medicare_er + futa + x.employer, lines=lines)


# ---------- the pay group's own charges ----------

def items_for(items: list[dict], basic: int, pay_before_items: int, exact) -> Extras:
    """Work out the pay group's charges. items: [{"id","name","kind","method","amount","rate","taxable","pre_tax"}];
    basic = basic pay; pay_before_items = gross pay before these charges; exact = the rounding of the currency."""
    x = Extras()
    for item in (i for i in items if i["kind"] == "earning"):
        amount = item["amount"] if item["method"] == "fixed" else exact(basic * Decimal(item["rate"]))
        if item["taxable"]:
            x.taxable += amount
            if not item.get("social_base", True):
                x.outside_social += amount
        else:
            x.exempt += amount
        x.lines.append(_item_line(item, amount))
    gross = pay_before_items + x.taxable + x.exempt
    for item in (i for i in items if i["kind"] != "earning"):
        if item["method"] == "fixed":
            amount = item["amount"]
        else:
            amount = exact((basic if item["method"] == "percent_basic" else gross) * Decimal(item["rate"]))
        if item["kind"] == "employer":
            x.employer += amount
        elif item["pre_tax"]:
            x.pre_tax += amount
        elif item.get("deduction_type") == "contribution":
            x.contributions += amount
        else:
            x.deductions += amount
        x.lines.append(_item_line(item, amount))
    return x


def _item_line(item: dict, amount: int) -> dict:
    line = {"code": "item", "item_id": item["id"], "label": item["name"], "kind": item["kind"], "amount": amount}
    if item["method"] != "fixed":
        line["rate"] = item["rate"]
    if item["kind"] == "deduction" and item["pre_tax"]:
        line["pre_tax"] = True
    if item["kind"] == "deduction":
        line["stage"] = "contribution" if item["pre_tax"] or item.get("deduction_type") == "contribution" else "withholding"
    if item.get("note"):
        line["note"] = item["note"]
    if item["kind"] == "earning" and not item["taxable"]:
        line["taxable"] = False
    return line
