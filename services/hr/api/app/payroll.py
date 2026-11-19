"""Rwanda payroll arithmetic: PAYE and RSSB contributions for one month's pay.

Sources (checked November 2026):
- PAYE bands: Rwanda Revenue Authority, "Calculate your Employment tax (PAYE)"
  https://www.rra.gov.rw/en/domestic-tax-services/employment-tax-paye/calculate-paye
- Pension 6% + 6% from 1 January 2025, rising by 1% + 1% each 1 January from 2027 to 20% in 2030:
  Presidential Order No 086/01 of 13 December 2024 (EY Global Tax News; PwC Worldwide Tax Summaries).
- Maternity 0.3% + 0.3%, occupational hazards 2% (employer), CBHI 0.5% of net pay (employee):
  PwC Worldwide Tax Summaries, Rwanda, Other taxes, and its sample calculation.

Rates change by law, so Nezal super admins keep them in the account service (Admin > Payroll rates)
and this service reads them from there. Each payslip keeps the rates it was worked out with, so a
closed month never changes.
"""

import time
from dataclasses import dataclass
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
CACHE_SECONDS = 300
_cache: dict = {"sets": None, "at": 0.0}


def _fetch() -> list[dict]:
    settings = get_settings()
    answer = httpx.get(f"{settings.identity_internal_url}/api/payroll-rates", params={"country": "RW"}, timeout=3)
    answer.raise_for_status()
    sets = answer.json()["sets"]
    for s in sets:  # refuse anything malformed rather than paying people with it
        date.fromisoformat(s["starts_on"])
        for key in RATE_KEYS:
            Decimal(s[key])
        assert s["paye_bands"] and s["paye_bands"][-1][0] is None
    if not sets:
        raise ValueError("no payroll rates")
    return sets


def rate_sets() -> tuple[list[dict], str]:
    """The rate sets and where they came from: 'platform' or 'built-in'."""
    now = time.monotonic()
    if _cache["sets"] is None or now - _cache["at"] > CACHE_SECONDS:
        try:
            _cache["sets"], _cache["at"] = _fetch(), now
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AssertionError, InvalidOperation):
            _cache["at"] = now  # try again later; keep the last good answer meanwhile
    if _cache["sets"] is None:
        return BUILT_IN, "built-in"
    return _cache["sets"], "platform"


def rates_for(month: date, sets: list[dict] | None = None) -> dict:
    source = "given"
    if sets is None:
        sets, source = rate_sets()
    ordered = sorted(sets, key=lambda s: s["starts_on"])
    chosen = ordered[0]
    for s in ordered:
        if date.fromisoformat(s["starts_on"]) <= month:
            chosen = s
    rates = {key: str(chosen[key]) for key in RATE_KEYS}
    rates["paye_bands"] = [[upper, str(rate)] for upper, rate in chosen["paye_bands"]]
    rates["starts_on"], rates["source"] = chosen["starts_on"], source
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


def work_out(basic: int, transport: int, housing: int, other_allowances: int, other_deductions: int,
             rates: dict[str, str]) -> Pay:
    """One employee's month. All cash pay is taxable; maternity leaves out the transport allowance."""
    # Payslips made before rates came from the platform have one "maternity" rate for both sides.
    r = {k: Decimal(str(rates.get(k, rates.get("maternity")))) for k in RATE_KEYS}
    gross = basic + transport + housing + other_allowances
    tax = paye(gross, rates.get("paye_bands"))
    pension_ee, pension_er = rwf(gross * r["pension_ee"]), rwf(gross * r["pension_er"])
    maternity_base = gross - transport
    maternity_ee, maternity_er = rwf(maternity_base * r["maternity_ee"]), rwf(maternity_base * r["maternity_er"])
    hazards = rwf(gross * r["hazards"])
    before_cbhi = gross - tax - pension_ee - maternity_ee
    cbhi = rwf(max(before_cbhi, 0) * r["cbhi"])
    net = before_cbhi - cbhi - other_deductions
    return Pay(gross=gross, taxable=gross, paye=tax, pension_ee=pension_ee, pension_er=pension_er,
               maternity_ee=maternity_ee, maternity_er=maternity_er, hazards_er=hazards, cbhi=cbhi,
               other_deductions=other_deductions, net=net,
               employer_cost=gross + pension_er + maternity_er + hazards)
