"""Several payrolls in one business (Rwanda monthly, USA biweekly), US federal rules, hourly pay, overtime."""

from datetime import date, timedelta

import pytest

from app import payroll
from app.payroll import BUILT_IN_US, W4, federal_withholding, rates_for, work_out_us
from app.routes.api import today

from .conftest import approve_payroll, client_for
from .test_hr import hire

US = rates_for(date(2026, 11, 1), BUILT_IN_US, country="US")


@pytest.fixture(autouse=True)
def no_cached_rates():
    payroll._cache.clear()
    yield
    payroll._cache.clear()


def test_federal_withholding_follows_pub_15t_worksheet_1a():
    rules = US["rules"]
    # Single, standard, $2,000 biweekly: (52,000 - 8,600) -> 1,240 + 12% x (43,400 - 19,900) = 4,060 a year / 26.
    assert federal_withholding(200_000, 26, W4("single"), rules) == 15_615
    # Married, Step 2 box, $5,000 semimonthly, $2,000 credits, $25 extra:
    # 120,000 -> 5,800 + 22% x 53,500 = 17,570 / 24 = 732.08 - 83.33 = 648.75 + 25.
    assert federal_withholding(500_000, 24, W4("married", True, 200_000, 0, 0, 2_500), rules) == 67_375
    assert federal_withholding(30_000, 26, W4("single"), rules) == 0  # under the standard amount


def test_social_security_cap_additional_medicare_and_futa():
    first = work_out_us(200_000, 0, 0, 0, 0, US, periods=26, w4=W4("single"))
    lines = {line["code"]: line["amount"] for line in first.lines}
    assert (lines["social_security"], lines["medicare"], lines["futa"]) == (12_400, 2_900, 1_200)
    assert (first.net, first.employer_cost) == (169_085, 216_500)
    near_cap = {l["code"]: l["amount"] for l in work_out_us(200_000, 0, 0, 0, 0, US, periods=26, w4=W4(), ytd=18_350_000).lines}
    assert near_cap["social_security"] == 6_200 and near_cap["futa"] == 0  # only $1,000 left under the wage base
    high = {l["code"]: l["amount"] for l in work_out_us(200_000, 0, 0, 0, 0, US, periods=26, w4=W4(), ytd=19_900_000).lines}
    assert high["social_security"] == 0 and high["additional_medicare"] == 900  # 0.9% on the $1,000 over $200,000


def test_two_payrolls_hourly_pay_and_overtime(kasha):
    c = client_for(kasha)
    groups = c.get("/api/payroll/groups").json()
    assert [(g["name"], g["country"], g["currency"]) for g in groups] == [("Rwanda payroll", "RW", "RWF")]
    rw = groups[0]
    assert c.post("/api/payroll/groups", json={"name": "USA", "country": "US", "frequency": "biweekly"}
                  ).json()["detail"]["code"] == "anchor_required"
    assert c.post("/api/payroll/groups", json={"name": "Rwanda weekly", "country": "RW", "frequency": "weekly",
                                               "anchor": "2026-01-05"}).json()["detail"]["code"] == "frequency_not_allowed"
    anchor = date(2026, 1, 5)
    us = c.post("/api/payroll/groups", json={"name": "USA payroll", "country": "US", "frequency": "biweekly",
                                             "anchor": str(anchor), "overtime_multiplier": "1.5"}).json()
    assert (us["currency"], us["decimals"]) == ("USD", 2)

    eric = hire(c, email="eric@kasha.rw")  # no pay group given: the first one, Rwanda
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                           "gross_salary": 500_000, "hours_per_week": 40})
    sarah = hire(c, "Sarah", "Davis", pay_group_id=us["id"], w4_filing_status="single")
    assert (sarah["currency"], sarah["pay_group"]) == ("USD", "USA payroll")
    assert c.post(f"/api/employees/{sarah['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                                   "pay_basis": "hourly"}).json()["detail"]["code"] == "hourly_rate_required"
    c.post(f"/api/employees/{sarah['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                            "pay_basis": "hourly", "hourly_rate": 2_500, "hours_per_week": 40})
    mike = hire(c, "Michael", "Johnson", pay_group_id=us["id"], w4_filing_status="married", overtime_eligible=False)
    c.post(f"/api/employees/{mike['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                           "gross_salary": 650_000, "hours_per_week": 40})

    # The last full biweekly period, and the last full month
    start = anchor + timedelta(days=((today() - anchor).days // 14 - 1) * 14)
    end = start + timedelta(days=13)
    month = (today().replace(day=1) - timedelta(days=1)).replace(day=1)
    periods = [p["start"] for p in c.get(f"/api/payroll/groups/{us['id']}/periods").json()]
    assert str(start) in periods

    staff = client_for(kasha, role="member")
    assert staff.post("/api/overtime", json={"employee_id": sarah["id"], "day": str(start), "hours": 2}).status_code == 403
    assert c.post("/api/overtime", json={"employee_id": mike["id"], "day": str(start), "hours": 2}
                  ).json()["detail"]["code"] == "not_overtime_eligible"
    assert c.post("/api/overtime", json={"employee_id": mike["id"], "day": str(start), "hours": 2, "compensation": "time_off"}
                  ).status_code == 201
    assert c.post("/api/overtime", json={"employee_id": sarah["id"], "day": str(today() + timedelta(days=1)), "hours": 2}
                  ).json()["detail"]["code"] == "future_day"
    for day, hours in ((start, 3), (start + timedelta(days=1), 1.5)):
        assert c.post("/api/overtime", json={"employee_id": sarah["id"], "day": str(day), "hours": hours}).status_code == 201
    eric_ot = c.post("/api/overtime", json={"employee_id": eric["id"], "day": str(month.replace(day=10)), "hours": 4, "note": "Stock count"})
    assert eric_ot.status_code == 201, eric_ot.text

    assert c.post("/api/payroll/runs", json={"pay_group_id": us["id"], "period_start": str(start + timedelta(days=1))}
                  ).json()["detail"]["code"] == "bad_period"
    run = c.post("/api/payroll/runs", json={"pay_group_id": us["id"], "period_start": str(start)})
    assert run.status_code == 201, run.text
    run = run.json()
    assert run["period_end"] == str(end) and run["pay_group"]["country"] == "US"
    slips = {s["employee"]: s for s in run["slips"]}
    assert set(slips) == {"Sarah Davis", "Michael Johnson"}  # Eric is on the Rwanda payroll
    sd = slips["Sarah Davis"]
    assert (sd["pay_basis"], sd["regular_hours"], sd["basic"]) == ("hourly", 80, 200_000)  # 40 h x 2 weeks x $25
    assert (sd["overtime_hours"], sd["overtime_pay"]) == (4.5, 16_875)  # 4.5 h x $25 x 1.5
    assert sd["gross"] == 216_875 and sd["currency"] == "USD"
    expected = work_out_us(200_000, 0, 0, 0, 0, US, 16_875, periods=26, w4=W4("single"))
    assert sd["net"] == expected.net and sd["taxes_ee"] == expected.taxes_ee
    mj = slips["Michael Johnson"]
    assert mj["basic"] == 300_000 and mj["overtime_pay"] == 0  # $6,500 a month x 12 / 26; exempt from overtime
    fit = next(l for l in mj["lines"] if l["code"] == "federal_income_tax")["amount"]
    assert fit == federal_withholding(300_000, 26, W4("married"), US["rules"])

    hours = c.put(f"/api/payroll/slips/{sd['id']}", json={"regular_hours": 76.5}).json()
    assert hours["basic"] == 191_250 and hours["gross"] == 191_250 + 16_875
    approved = approve_payroll(kasha, run['id']).json()
    assert approved["status"] == "approved" and approved["line_totals"]["futa"] > 0
    locked = next(r for r in c.get("/api/overtime", params={"month": start.strftime("%Y-%m")}).json()["records"]
                  if r["employee"] == "Sarah Davis" and r["day"] == str(start))
    assert c.delete(f"/api/overtime/{locked['id']}").json()["detail"]["code"] == "payroll_approved"
    assert c.post("/api/overtime", json={"employee_id": sarah["id"], "day": str(start), "hours": 1}
                  ).json()["detail"]["code"] == "payroll_approved"
    declaration = c.get(f"/api/payroll/runs/{run['id']}/declaration.csv").text
    assert "federal_income_tax" in declaration and "TOTAL" in declaration
    payments = c.get(f"/api/payroll/runs/{run['id']}/payments.csv").text
    assert ",USD" in payments

    # The next period counts the wages already paid this year.
    nxt = c.post("/api/payroll/runs", json={"pay_group_id": us["id"], "period_start": str(start + timedelta(days=14))})
    if nxt.status_code == 201:  # only when that period has started
        assert nxt.json()["period_start"] == str(start + timedelta(days=14))

    # Rwanda's month is separate, in RWF, with Eric's overtime: 4 h x (500,000 x 12 / (52 x 40)) x 1 (Rwanda's default)
    rwanda = c.post("/api/payroll/runs", json={"month": month.strftime("%Y-%m")}).json()
    assert [s["employee"] for s in rwanda["slips"]] == ["Eric Mugisha"] and rwanda["pay_group"]["id"] == rw["id"]
    ot = c.get("/api/overtime", params={"month": month.strftime("%Y-%m")}).json()
    info = (rwanda["slips"][0]["overtime_hours"], rwanda["slips"][0]["contract_salary"], rwanda["pay_group"]["overtime_multiplier"],
            [(r["employee"], r["day"], r["hours"], r["compensation"]) for r in ot["records"]],
            c.get(f"/api/employees/{eric['id']}").json().get("overtime_eligible"))
    assert rwanda["slips"][0]["overtime_pay"] == round(4 * 500_000 * 12 / (52 * 40)), info
    assert rwanda["slips"][0]["gross"] == 500_000 + rwanda["slips"][0]["overtime_pay"]
    totals = {r["period_start"]: r["pay_group"]["currency"] for r in c.get("/api/payroll/runs").json()}
    assert totals[str(start)] == "USD" and totals[str(month)] == "RWF"
    summary = c.get("/api/overtime", params={"month": month.strftime("%Y-%m")}).json()
    assert any(t["employee"] == "Eric Mugisha" and t["pay"] == 4 for t in summary["totals"])


def test_each_pay_group_has_its_own_charges(kasha):
    from app.payroll import BUILT_IN, Extras, items_for, rwf, work_out

    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]
    assert c.post(f"/api/payroll/groups/{rw['id']}/items", json={"name": "Bonus", "kind": "earning", "method": "percent_gross",
                                                                  "rate": "0.1"}).json()["detail"]["code"] == "earning_on_gross"
    assert c.post(f"/api/payroll/groups/{rw['id']}/items", json={"name": "X", "kind": "deduction", "method": "percent_basic",
                                                                  "rate": "1.5"}).json()["detail"]["code"] == "invalid"
    rama = c.post(f"/api/payroll/groups/{rw['id']}/items", json={"name": "Medical insurance (RAMA)", "kind": "deduction",
                                                                  "method": "percent_basic", "rate": "0.075"}).json()
    c.post(f"/api/payroll/groups/{rw['id']}/items", json={"name": "Medical insurance (RAMA)", "kind": "employer",
                                                          "method": "percent_basic", "rate": "0.075"})
    c.post(f"/api/payroll/groups/{rw['id']}/items", json={"name": "Lunch", "kind": "earning", "amount": 20_000, "taxable": False})
    assert [i["name"] for i in c.get(f"/api/payroll/groups/{rw['id']}/items").json()][0] == "Medical insurance (RAMA)"

    eric = hire(c)
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})
    month = (today().replace(day=1) - timedelta(days=1)).replace(day=1)
    slip = c.post("/api/payroll/runs", json={"month": month.strftime("%Y-%m")}).json()["slips"][0]
    rates = rates_for(month, BUILT_IN)
    items = [{"id": "a", "name": "RAMA", "kind": "deduction", "method": "percent_basic", "amount": 0, "rate": "0.075", "taxable": True, "pre_tax": False},
             {"id": "b", "name": "RAMA", "kind": "employer", "method": "percent_basic", "amount": 0, "rate": "0.075", "taxable": True, "pre_tax": False},
             {"id": "c", "name": "Lunch", "kind": "earning", "method": "fixed", "amount": 20_000, "rate": "0", "taxable": False, "pre_tax": False}]
    expected = work_out(500_000, 0, 0, 0, 0, rates, 0, items_for(items, 500_000, 500_000, rwf))
    assert slip["gross"] == 520_000 and slip["paye"] == expected.paye == work_out(500_000, 0, 0, 0, 0, rates).paye  # lunch is not taxed
    assert slip["net"] == expected.net and slip["deductions_all"] == 37_500
    assert slip["employer_cost"] == expected.employer_cost and isinstance(Extras(), Extras)
    labels = [(l.get("label"), l["kind"], l["amount"]) for l in slip["lines"] if l["code"] == "item"]
    assert ("Medical insurance (RAMA)", "deduction", 37_500) in labels and ("Lunch", "earning", 20_000) in labels
    c.delete(f"/api/payroll/items/{rama['id']}")
    again = c.post(f"/api/payroll/runs/{slip['run_id']}/refresh").json()["slips"][0]
    assert again["deductions_all"] == 0


def test_a_401k_is_taken_before_federal_income_tax_only():
    from app.payroll import Extras

    plain = work_out_us(300_000, 0, 0, 0, 0, US, periods=26, w4=W4("single"))
    k401 = work_out_us(300_000, 0, 0, 0, 0, US, periods=26, w4=W4("single"), extras=Extras(pre_tax=15_000))
    fit = lambda p: next(l["amount"] for l in p.lines if l["code"] == "federal_income_tax")  # noqa: E731
    ss = lambda p: next(l["amount"] for l in p.lines if l["code"] == "social_security")  # noqa: E731
    assert fit(k401) == federal_withholding(285_000, 26, W4("single"), US["rules"]) < fit(plain)
    assert ss(k401) == ss(plain)  # Social Security still on the full wages
    assert k401.net == 300_000 - fit(k401) - ss(k401) - 4_350 - 15_000
