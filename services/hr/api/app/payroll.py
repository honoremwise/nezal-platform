"""Rwanda payroll arithmetic: PAYE and RSSB contributions for one month's pay.

Sources (checked November 2026):
- PAYE bands: Rwanda Revenue Authority, "Calculate your Employment tax (PAYE)"
  https://www.rra.gov.rw/en/domestic-tax-services/employment-tax-paye/calculate-paye
- Pension 6% + 6% from 1 January 2025, rising by 1% + 1% each 1 January from 2027 to 20% in 2030:
  Presidential Order No 086/01 of 13 December 2024 (EY Global Tax News; PwC Worldwide Tax Summaries).
- Maternity 0.3% + 0.3%, occupational hazards 2% (employer), CBHI 0.5% of net pay (employee):
  PwC Worldwide Tax Summaries, Rwanda, Other taxes, and its sample calculation.

Rates can change by law. Each payslip keeps the rates it was worked out with, so a closed month
never changes; add a new line to RATES when the law changes.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

# (monthly taxable pay up to, rate). The last band has no upper limit.
PAYE_BANDS: list[tuple[int | None, Decimal]] = [
    (60_000, Decimal("0")),
    (100_000, Decimal("0.10")),
    (200_000, Decimal("0.20")),
    (None, Decimal("0.30")),
]

# From this date: pension (employee, employer), maternity (each side), occupational hazards (employer), CBHI (employee).
RATES: list[tuple[date, dict[str, str]]] = [
    (date(2025, 1, 1), {"pension_ee": "0.06", "pension_er": "0.06", "maternity": "0.003", "hazards": "0.02", "cbhi": "0.005"}),
    (date(2027, 1, 1), {"pension_ee": "0.07", "pension_er": "0.07", "maternity": "0.003", "hazards": "0.02", "cbhi": "0.005"}),
    (date(2028, 1, 1), {"pension_ee": "0.08", "pension_er": "0.08", "maternity": "0.003", "hazards": "0.02", "cbhi": "0.005"}),
    (date(2029, 1, 1), {"pension_ee": "0.09", "pension_er": "0.09", "maternity": "0.003", "hazards": "0.02", "cbhi": "0.005"}),
    (date(2030, 1, 1), {"pension_ee": "0.10", "pension_er": "0.10", "maternity": "0.003", "hazards": "0.02", "cbhi": "0.005"}),
]


def rates_for(month: date) -> dict[str, str]:
    chosen = RATES[0][1]
    for start, rates in RATES:
        if month >= start:
            chosen = rates
    return dict(chosen)


def rwf(amount: Decimal) -> int:
    """Whole francs, halves rounded up."""
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def paye(taxable: int) -> int:
    tax, lower = Decimal(0), 0
    for upper, rate in PAYE_BANDS:
        top = taxable if upper is None else min(taxable, upper)
        if top > lower:
            tax += (top - lower) * rate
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
    r = {k: Decimal(v) for k, v in rates.items()}
    gross = basic + transport + housing + other_allowances
    tax = paye(gross)
    pension_ee, pension_er = rwf(gross * r["pension_ee"]), rwf(gross * r["pension_er"])
    maternity_base = gross - transport
    maternity_ee = maternity_er = rwf(maternity_base * r["maternity"])
    hazards = rwf(gross * r["hazards"])
    before_cbhi = gross - tax - pension_ee - maternity_ee
    cbhi = rwf(max(before_cbhi, 0) * r["cbhi"])
    net = before_cbhi - cbhi - other_deductions
    return Pay(gross=gross, taxable=gross, paye=tax, pension_ee=pension_ee, pension_er=pension_er,
               maternity_ee=maternity_ee, maternity_er=maternity_er, hazards_er=hazards, cbhi=cbhi,
               other_deductions=other_deductions, net=net,
               employer_cost=gross + pension_er + maternity_er + hazards)
