"""Rwanda payroll: PAYE bands, RSSB contributions, monthly runs, payslips and declaration files."""

from datetime import date, timedelta

import pytest

from app import payroll
from app.payroll import BUILT_IN, paye, rates_for, work_out
from app.routes.api import today

from .conftest import approve_payroll, client_for
from .test_hr import hire

RATES_2026 = rates_for(date(2026, 11, 1), BUILT_IN)


@pytest.fixture(autouse=True)
def no_cached_rates():
    payroll._cache.clear()
    yield
    payroll._cache.clear()


def test_paye_bands():
    assert [paye(x) for x in (0, 60_000, 60_001, 100_000, 200_000, 250_000)] == [0, 0, 0, 4_000, 24_000, 39_000]


def test_matches_the_pwc_worked_example():
    # PwC Worldwide Tax Summaries, Rwanda, sample calculation: taxable pay 4,953,000 a month.
    p = work_out(4_953_000, 0, 0, 0, 0, RATES_2026)
    assert (p.paye, p.pension_ee, p.maternity_ee, p.cbhi, p.net) == (1_449_900, 297_180, 14_859, 15_955, 3_175_106)


def test_a_regular_salary_and_the_transport_allowance():
    p = work_out(500_000, 0, 0, 0, 0, RATES_2026)
    assert (p.paye, p.pension_ee, p.pension_er, p.maternity_ee, p.hazards_er, p.cbhi, p.net, p.employer_cost) == (
        114_000, 30_000, 30_000, 1_500, 10_000, 1_773, 352_727, 541_500)
    t = work_out(500_000, 50_000, 0, 0, 0, RATES_2026)
    assert t.gross == 550_000 and t.maternity_ee == 1_500  # maternity leaves the transport allowance out
    assert rates_for(date(2027, 1, 1), BUILT_IN)["pension_ee"] == "0.07"
    assert rates_for(date(2026, 12, 1), BUILT_IN)["pension_ee"] == "0.06"


def test_rates_come_from_the_platform_and_fall_back_when_it_is_down(kasha, monkeypatch):
    assert payroll.rate_sets()[1] == "built-in"  # nothing answers in the tests
    payroll._cache.clear()
    platform = [{**BUILT_IN[0], "pension_ee": "0.05", "paye_bands": [[100_000, "0"], [None, "0.25"]]}]
    monkeypatch.setattr(payroll, "_fetch", lambda country="RW": platform)
    rates = rates_for(date(2026, 11, 1))
    assert rates["source"] == "platform" and rates["pension_ee"] == "0.05"
    assert paye(300_000, rates["paye_bands"]) == 50_000
    c = client_for(kasha)
    assert c.get("/api/payroll/rates").json()["pension_ee"] == "0.05"
    eric = hire(c)
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                           "gross_salary": 300_000})
    run = c.post("/api/payroll/runs", json={"month": months_back(1).strftime("%Y-%m")}).json()
    slip = run["slips"][0]
    assert (slip["paye"], slip["pension_ee"], slip["rates"]["source"]) == (50_000, 15_000, "platform")

    def down(country="RW"):
        raise payroll.httpx.ConnectError("down")
    monkeypatch.setattr(payroll, "_fetch", down)
    payroll._cache["RW"]["at"] = -1e9  # time to ask again: the last good answer is kept
    assert payroll.rate_sets() == (platform, "platform")


def months_back(n: int) -> date:
    m = today().replace(day=1)
    for _ in range(n):
        m = (m - timedelta(days=1)).replace(day=1)
    return m


def test_a_month_from_draft_to_paid(kasha, simba):
    c = client_for(kasha)
    two, one = months_back(2), months_back(1)
    eric = hire(c, email="eric@kasha.rw", national_id="1199080012345123", bank_name="BK", bank_account="000123")
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                           "gross_salary": 500_000, "job_title": "Cashier"})
    late = one.replace(day=11)
    aline = hire(c, "Aline", "Uwase", hire_date=str(late), email="aline@kasha.rw", momo_number="0788000111")
    c.post(f"/api/employees/{aline['id']}/contracts", json={"kind": "fixed_term", "start_date": str(late),
                                                            "end_date": str(late + timedelta(days=365)), "gross_salary": 310_000})
    hire(c, "No", "Contract")

    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.get("/api/payroll/runs").status_code == 403
    assert c.post("/api/payroll/runs", json={"month": str(today().replace(day=1) + timedelta(days=40))[:7]}
                  ).json()["detail"]["code"] == "bad_month"

    first = c.post("/api/payroll/runs", json={"month": two.strftime("%Y-%m")})
    assert first.status_code == 201, first.text
    assert [s["employee"] for s in first.json()["slips"]] == ["Eric Mugisha"]
    assert [x["name"] for x in first.json()["without_contract"]] == ["No Contract"]
    slip = first.json()["slips"][0]
    changed = c.put(f"/api/payroll/slips/{slip['id']}", json={"transport": 40_000, "other_deductions": 20_000,
                                                             "deduction_note": "Salary advance"}).json()
    assert changed["gross"] == 540_000 and changed["net"] == work_out(500_000, 40_000, 0, 0, 20_000, RATES_2026).net
    assert c.put(f"/api/payroll/slips/{slip['id']}", json={"other_deductions": 9_000_000}
                 ).json()["detail"]["code"] == "negative_net"
    assert c.post("/api/payroll/runs", json={"month": two.strftime("%Y-%m")}).json()["detail"]["code"] == "payroll_exists"

    run = c.post("/api/payroll/runs", json={"month": one.strftime("%Y-%m")}).json()
    slips = {s["employee"]: s for s in run["slips"]}
    assert slips["Eric Mugisha"]["transport"] == 40_000 and slips["Eric Mugisha"]["other_deductions"] == 0  # allowance repeats
    days = slips["Aline Uwase"]["days_in_month"]
    assert slips["Aline Uwase"]["days_paid"] == days - 10
    assert slips["Aline Uwase"]["basic"] == round(310_000 * (days - 10) / days)
    assert run["totals"]["net"] == sum(s["net"] for s in run["slips"])
    assert staff.get("/api/me/payslips").json() == []  # nothing until approved

    approved = approve_payroll(kasha, run['id'])
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    eric_slip = slips["Eric Mugisha"]["id"]
    assert c.put(f"/api/payroll/slips/{eric_slip}", json={}).json()["detail"]["code"] == "payroll_approved"
    assert c.delete(f"/api/payroll/runs/{run['id']}").json()["detail"]["code"] == "payroll_approved"
    assert c.post(f"/api/payroll/runs/{run['id']}/refresh").json()["detail"]["code"] == "payroll_approved"

    mine = staff.get("/api/me/payslips").json()
    assert [s["month"] for s in mine] == [one.strftime("%Y-%m")]
    own = staff.get(f"/api/payslips/{eric_slip}").json()
    assert own["national_id"] == "1199080012345123" and own["paid_to"] == "BK 000123"
    other = client_for(kasha, role="member", email="aline@kasha.rw")
    assert other.get(f"/api/payslips/{eric_slip}").status_code == 404
    assert client_for(simba).get(f"/api/payroll/runs/{run['id']}").status_code == 404

    declaration = c.get(f"/api/payroll/runs/{run['id']}/declaration.csv")
    assert declaration.status_code == 200 and "TOTAL" in declaration.text and "1199080012345123" in declaration.text
    assert c.get(f"/api/payroll/runs/{first.json()['id']}/payments.csv").json()["detail"]["code"] == "approve_first"
    payments = c.get(f"/api/payroll/runs/{run['id']}/payments.csv").text
    assert "momo,,0788000111" in payments and "bank,BK,000123" in payments
    assert c.post(f"/api/payroll/runs/{run['id']}/paid").json()["status"] == "paid"
    assert c.delete(f"/api/payroll/runs/{first.json()['id']}").status_code == 204
    assert [r["month"] for r in c.get("/api/payroll/runs").json()] == [one.strftime("%Y-%m")]


def test_demo_staff_seed():
    from app import demo
    from app.db import tenant_session
    from app.models import Employee

    added = dict(demo.seed())
    assert added["Simba Market"] == 10 and dict(demo.seed())["Simba Market"] == 0  # once only
    org = demo.org_id("simba-market")
    with tenant_session(org) as db:
        people = {e.email: e for e in db.query(Employee).filter(Employee.org_id == org)}
    cashier = people["cashier@simba-market.demo.rw"]
    assert cashier.manager_id == people["shop-manager@simba-market.demo.rw"].id
    hr = client_for(demo_business("simba-market", "Simba Market"), role="member", email="employee@simba-market.demo.rw")
    assert hr.get("/api/me/employee").json()["job_title"] == "Officer"


def demo_business(slug, name):
    from app import demo

    from .conftest import Business

    b = Business(slug, name)
    b.id = demo.org_id(slug)
    return b


def test_an_older_demo_gets_the_us_payroll():
    from app import demo

    simba = demo_business("simba-market", "Simba Market")
    hire(client_for(simba), "Old", "Demo")  # seeded before the US payroll existed
    assert dict(demo.seed())["Simba Market"] == 2
    groups = [g["name"] for g in client_for(simba).get("/api/payroll/groups").json()]
    assert groups == ["Rwanda payroll", "USA payroll"] and dict(demo.seed())["Simba Market"] == 0


def test_a_payroll_to_download_as_excel_pdf_and_all_payslips(kasha):
    """The payroll register (everyone's pay line by line, with totals) as Excel and PDF, and every payslip in one PDF;
    only for people who manage pay."""
    import io

    from openpyxl import load_workbook

    c = client_for(kasha)
    for first, salary in (("Eric", 300_000), ("Aline", 450_000)):
        e = hire(c, first, "Test", email=f"{first.lower()}@kasha.rw")
        c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": salary})
    run = c.post("/api/payroll/runs", json={"month": months_back(1).strftime("%Y-%m")}).json()

    x = c.get(f"/api/payroll/runs/{run['id']}/payroll.xlsx")
    assert x.status_code == 200 and x.headers["content-disposition"].startswith("attachment;")
    ws = load_workbook(io.BytesIO(x.content)).active
    heads = [cell.value for cell in ws[4]]
    assert heads[:5] == ["Code", "Employee", "Job title", "Department", "Days paid"]
    assert {"Basic salary", "Gross pay", "PAYE (income tax)", "Net pay", "Total cost"} <= set(heads)
    names = [ws.cell(r, 2).value for r in range(5, 8)]
    assert names[:2] == ["Aline Test", "Eric Test"] and names[2].startswith("TOTAL (2 people)")
    gross = heads.index("Gross pay") + 1
    assert ws.cell(7, gross).value == ws.cell(5, gross).value + ws.cell(6, gross).value == sum(s["gross"] for s in run["slips"])

    p = c.get(f"/api/payroll/runs/{run['id']}/payroll.pdf")
    assert p.status_code == 200 and p.content.startswith(b"%PDF")
    slips = c.get(f"/api/payroll/runs/{run['id']}/payslips.pdf")
    assert slips.status_code == 200 and slips.content.count(b"/Type /Page /Parent") == 2  # one page per person
    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.get(f"/api/payroll/runs/{run['id']}/payroll.xlsx").status_code == 403
