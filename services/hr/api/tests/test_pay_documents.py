"""Payslip PDF and email, corrections after approval, payment files, the journal, final pay, certificate of service."""

from datetime import date

from app import notify
from app.routes.pay_documents import journal

from .conftest import approve_payroll, client_for
from .test_hr import hire


def setup(c):
    eric = hire(c, email="eric@kasha.rw", bank_name="BK", bank_account="000123", national_id="1199080012345123")
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})
    aline = hire(c, "Aline", "Uwase", email="aline@kasha.rw", momo_number="0788000111")
    c.post(f"/api/employees/{aline['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 300_000})
    return eric, aline


def test_payslips_corrections_files_and_journal(kasha):
    c = client_for(kasha)
    eric, aline = setup(c)
    run = c.post("/api/payroll/runs", json={"month": "2026-09"}).json()
    slip = next(s for s in run["slips"] if s["employee"] == "Eric Mugisha")
    assert c.post(f"/api/payroll/runs/{run['id']}/email-payslips").json()["detail"]["code"] == "approve_first"
    approve_payroll(kasha, run['id'])

    pdf = client_for(kasha, role="member", email="eric@kasha.rw").get(f"/api/payslips/{slip['id']}/payslip.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client_for(kasha, role="member", email="aline@kasha.rw").get(f"/api/payslips/{slip['id']}/payslip.pdf").status_code == 404
    notify.OUTBOX.clear()
    sent = c.post(f"/api/payroll/runs/{run['id']}/email-payslips").json()
    assert sent["sent"] == 2 and c.post(f"/api/payroll/runs/{run['id']}/email-payslips").json()["sent"] == 0  # once only
    mail = next(m for m in notify.OUTBOX if m["To"] == "eric@kasha.rw")
    assert [a.get_filename() for a in mail.iter_attachments()] == ["payslip-2026-09.pdf"]

    # Corrections go to a later month, never into the approved payroll.
    assert c.post(f"/api/payroll/slips/{slip['id']}/correction", json={"kind": "arrears", "amount": 50_000, "month": "2026-09"}
                  ).json()["detail"]["code"] == "later_month"
    fixed = c.post(f"/api/payroll/slips/{slip['id']}/correction", json={"kind": "arrears", "amount": 50_000, "month": "2026-10"}).json()
    assert fixed["component"] == "Arrears" and fixed["note"] == "Correction of September 2026"
    october = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    eric_oct = next(s for s in october["slips"] if s["employee"] == "Eric Mugisha")
    assert eric_oct["gross"] == 550_000

    # Payment files: default layout, then the bank's own.
    default = c.get(f"/api/payroll/runs/{run['id']}/payment-file.csv").text
    assert "Employee code,Name,Method,Bank,Account or number,Amount,Currency" in default and "BK,000123" in default
    c.put("/api/settings/payment-file", json={"columns": ["account", "amount", "name", "reference"], "delimiter": ";", "header": False})
    bank = c.get(f"/api/payroll/runs/{run['id']}/payment-file.csv", params={"channel": "bank"}).text.strip("﻿").strip()
    assert bank == f"000123;{slip['net']};Eric Mugisha;Salary 2026-09"
    momo = c.get(f"/api/payroll/runs/{run['id']}/payment-file.csv", params={"channel": "momo"}).text
    assert "0788000111" in momo and "000123" not in momo
    assert client_for(kasha, role="member").put("/api/settings/payment-file", json={"columns": ["name"]}).status_code == 403

    # The journal balances, with the company's account codes.
    c.put("/api/settings/journal-accounts", json={"accounts": {"salaries": "6411", "net_pay": "4210"}})
    text = c.get(f"/api/payroll/runs/{run['id']}/journal.csv").text
    assert "6411" in text and "4210" in text and "Difference" not in text


def test_final_pay_and_certificate(kasha):
    c = client_for(kasha)
    eric, _ = setup(c)
    left = date(2026, 10, 15)
    plan = c.get(f"/api/employees/{eric['id']}/final-pay", params={"left_on": str(left)}).json()
    assert plan["unused_days"] > 0 and plan["daily_rate"] == round(500_000 / (5 * 52 / 12))
    done = c.post(f"/api/employees/{eric['id']}/final-pay", json={"left_on": str(left), "reason": "Resigned",
                                                                  "leave_pay": plan["leave_pay"], "leave_days": plan["unused_days"],
                                                                  "notice_pay": 100_000, "deduction": 20_000, "deduction_note": "Advance"}).json()
    assert [x["component"] for x in done["charges"]] == ["Unused leave pay", "Notice pay", "Final pay - owed"]
    assert c.get(f"/api/employees/{eric['id']}").json()["status"] == "left"
    run = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    s = next(x for x in run["slips"] if x["employee"] == "Eric Mugisha")
    assert s["days_paid"] == 15
    labels = {line.get("label") for line in s["lines"]}
    assert {"Unused leave pay", "Notice pay", "Final pay - owed"} <= labels
    cert = c.get(f"/api/employees/{eric['id']}/certificate-of-service.pdf")
    assert cert.status_code == 200 and cert.content.startswith(b"%PDF")
    hr = client_for(kasha, role="member", email="hr@kasha.rw")
    c.post("/api/hr-roles", json={"email": "hr@kasha.rw", "role": "hr"})
    assert hr.get(f"/api/employees/{eric['id']}/final-pay", params={"left_on": str(left)}).json()["detail"]["code"] == "no_pay_access"


def test_journal_balances_on_its_own():
    class S:
        gross, net = 1000, 700
        lines = [{"code": "paye", "kind": "tax", "amount": 200}, {"code": "pension", "kind": "tax", "amount": 60},
                 {"code": "item", "kind": "deduction", "amount": 40}, {"code": "pension_er", "kind": "employer", "amount": 60}]

    class R:
        slips = [S()]

    rows = journal(R())
    assert sum(r[1] for r in rows) == sum(r[2] for r in rows) == 1060


def test_pay_trends(kasha):
    c = client_for(kasha)
    setup(c)
    for month in ("2026-08", "2026-09"):
        run = c.post("/api/payroll/runs", json={"month": month}).json()
        approve_payroll(kasha, run["id"])
    c.post("/api/payroll/runs", json={"month": "2026-10"})  # a draft: not in the trends
    assert client_for(kasha, role="member", email="eric@kasha.rw").get("/api/reports/pay-trends").status_code == 403
    t = c.get("/api/reports/pay-trends").json()
    assert [m["month"] for m in t["months"]] == ["2026-08", "2026-09"] and t["latest"] == "2026-09"
    last = t["months"][-1]
    assert (last["people"], last["gross"], last["average_gross"], last["median_gross"]) == (2, 800_000, 400_000, 400_000)
    assert sum(last["parts"].values()) == last["employer_cost"]  # where the money goes adds up
    assert last["parts"]["employee_contributions"] > 0 and last["parts"]["income_tax"] > 0
    assert sum(b["people"] for b in t["bands"]) == 2
    assert t["departments"][0]["previous_cost"] == t["departments"][0]["employer_cost"]
