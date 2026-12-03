"""The books: the starter chart of accounts, invoices and bills posted, paid and voided, expenses, journals,
reports that balance, banking and reconciliation, budgets, closed periods, who may change what, and each business
seeing only its own books."""

from datetime import date, timedelta

from .conftest import client_for

TODAY = date.today()
D = (TODAY - timedelta(days=20)).isoformat()


def acc(c, code):
    return next(a for a in c.get("/api/accounts").json() if a["code"] == code)


def vat18(c):
    return next(t for t in c.get("/api/taxes").json() if t["rate"] == 18)


def customer(c, name="Kigali Hotels", kind="customer", terms=15):
    return c.post("/api/contacts", json={"kind": kind, "name": name, "email": "pay@hotels.rw", "terms_days": terms}).json()


def test_a_new_business_starts_with_a_chart_of_accounts_and_vat(kasha):
    c = client_for(kasha)
    accounts = {a["code"]: a for a in c.get("/api/accounts").json()}
    assert accounts["1100"]["key"] == "receivable" and accounts["2100"]["detail"] == "vat_out" and accounts["4000"]["type"] == "income"
    assert [t["name"] for t in c.get("/api/taxes").json()][0] == "VAT 18%"
    new = c.post("/api/accounts", json={"name": "Marketing", "type": "expense", "detail": "expense"}).json()
    assert new["code"] == "6010" or new["code"].startswith("6")
    assert c.post("/api/accounts", json={"name": "X", "type": "expense", "detail": "bank"}).status_code == 422
    assert c.put(f"/api/accounts/{accounts['1100']['id']}", json={**accounts["1100"], "is_active": False}).json()["detail"]["code"] == "system_account"


def test_an_invoice_is_posted_paid_and_shows_in_the_reports(kasha, outbox):
    c = client_for(kasha)
    hotel = customer(c)
    sales, bank, vat = acc(c, "4000"), acc(c, "1000"), vat18(c)
    draft = c.post("/api/invoices", json={"contact_id": hotel["id"], "date": D, "reference": "PO-77", "lines": [
        {"description": "Catering platter", "quantity": 3, "unit_price": 100_000, "account_id": sales["id"], "tax_rate_id": vat["id"]},
        {"description": "Delivery", "quantity": 1, "unit_price": 20_000, "account_id": sales["id"]}]}).json()
    assert (draft["status"], draft["subtotal"], draft["tax"], draft["total"]) == ("draft", 320_000, 54_000, 374_000)
    assert draft["due_date"] == (date.fromisoformat(D) + timedelta(days=15)).isoformat()
    assert c.get("/api/reports/trial-balance").json()["rows"] == []  # a draft is not in the books
    inv = c.post(f"/api/invoices/{draft['id']}/approve").json()
    assert inv["status"] == "open" and inv["due"] == 374_000
    assert acc(c, "1100")["balance"] == 374_000 and acc(c, "2100")["balance"] == 54_000 and acc(c, "4000")["balance"] == 320_000
    assert c.put(f"/api/invoices/{inv['id']}", json={"contact_id": hotel["id"], "date": D, "lines": [{"description": "x", "unit_price": 1}]}).json()["detail"]["code"] == "not_a_draft"

    assert c.post(f"/api/invoices/{inv['id']}/payments", json={"date": D, "amount": 500_000, "account_id": bank["id"]}).json()["detail"]["code"] == "more_than_due"
    part = c.post(f"/api/invoices/{inv['id']}/payments", json={"date": D, "amount": 174_000, "account_id": bank["id"], "reference": "BK1"}).json()
    assert (part["status"], part["paid"], part["due"]) == ("open", 174_000, 200_000)
    done = c.post(f"/api/invoices/{inv['id']}/payments", json={"date": TODAY.isoformat(), "amount": 200_000, "account_id": bank["id"]}).json()
    assert done["status"] == "paid" and len(done["payments"]) == 2
    assert acc(c, "1000")["balance"] == 374_000 and acc(c, "1100")["balance"] == 0

    pnl = c.get("/api/reports/profit-and-loss", params={"since": D}).json()
    assert pnl["totals"]["income"] == 320_000 and pnl["net_profit"] == 320_000
    bs = c.get("/api/reports/balance-sheet").json()
    assert bs["balanced"] and bs["totals"]["asset"] == 374_000
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]
    assert c.get("/api/reports/vat", params={"since": D, "until": TODAY.isoformat()}).json()["output_vat"] == 54_000
    cash = c.get("/api/reports/cash-flow", params={"since": D}).json()
    assert cash["closing"] == 374_000 and cash["totals"]["operating"] == 374_000

    sent = c.post(f"/api/invoices/{inv['id']}/send").json()
    assert sent["sent_at"] and outbox[-1]["To"] == "pay@hotels.rw"
    assert any(p.get_filename() == f"invoice-{inv['number']}.pdf" for p in outbox[-1].iter_attachments())
    assert c.get(f"/api/invoices/{inv['id']}/invoice.pdf").content[:4] == b"%PDF"


def test_bills_expenses_and_voiding_reverse_the_books(kasha):
    c = client_for(kasha)
    vendor = customer(c, "Kigali Office Supplies", "vendor", 30)
    office, bank, vat = acc(c, "6400"), acc(c, "1000"), vat18(c)
    bill = c.post("/api/bills?approve=true", json={"contact_id": vendor["id"], "date": D, "reference": "INV-9", "lines": [
        {"description": "Paper", "quantity": 10, "unit_price": 5_000, "account_id": office["id"], "tax_rate_id": vat["id"]}]}).json()
    assert (bill["status"], bill["total"]) == ("open", 59_000)
    assert acc(c, "2000")["balance"] == 59_000 and acc(c, "1200")["balance"] == 9_000
    aged = c.get("/api/reports/aged-payables").json()
    assert aged["totals"]["total"] == 59_000
    paid = c.post(f"/api/bills/{bill['id']}/payments", json={"date": TODAY.isoformat(), "amount": 59_000, "account_id": bank["id"]}).json()
    assert paid["status"] == "paid" and acc(c, "1000")["balance"] == -59_000

    expense = c.post("/api/expenses", json={"date": D, "paid_from": bank["id"], "payee": "Moto taxi", "lines": [
        {"account_id": acc(c, "6500")["id"], "description": "Trips to clients", "amount": 10_000}]}).json()
    assert expense["source"] == "expense" and acc(c, "6500")["balance"] == 10_000

    voided = c.post(f"/api/bills/{bill['id']}/void", json={"reason": "Sent twice"}).json()
    assert voided["status"] == "void" and voided["paid"] == 0
    assert acc(c, "2000")["balance"] == 0 and acc(c, "6400")["balance"] == 0 and acc(c, "1000")["balance"] == -10_000
    sources = [j["source"] for j in c.get("/api/journals").json()]
    assert sources.count("void") == 2  # the payment, then the bill
    assert "bill.voided" in [e["action"] for e in c.get("/api/audit").json()]


def test_manual_journals_balance_and_closed_periods_stay_closed(kasha):
    c = client_for(kasha)
    bank, capital = acc(c, "1000"), acc(c, "3000")
    bad = c.post("/api/journals", json={"date": D, "memo": "Capital", "lines": [
        {"account_id": bank["id"], "debit": 1_000}, {"account_id": capital["id"], "credit": 900}]})
    assert bad.json()["detail"]["code"] == "not_balanced"
    j = c.post("/api/journals", json={"date": D, "memo": "Capital brought in", "lines": [
        {"account_id": bank["id"], "debit": 5_000_000}, {"account_id": capital["id"], "credit": 5_000_000}]}).json()
    assert j["total"] == 5_000_000
    assert c.post("/api/journals", json={"date": D, "memo": "x", "lines": [
        {"account_id": acc(c, "1100")["id"], "debit": 1}, {"account_id": capital["id"], "credit": 1}]}).json()["detail"]["code"] == "use_documents"
    ledger = c.get(f"/api/ledger/{bank['id']}", params={"since": D}).json()
    assert ledger["closing"] == 5_000_000 and ledger["lines"][0]["balance"] == 5_000_000
    c.put("/api/company", json={"closed_until": TODAY.isoformat(), "vat_registered": True})
    late = c.post("/api/journals", json={"date": D, "memo": "Late", "lines": [
        {"account_id": bank["id"], "debit": 1}, {"account_id": capital["id"], "credit": 1}]})
    assert late.json()["detail"]["code"] == "period_closed"
    assert c.post(f"/api/journals/{j['id']}/reverse", json={"reason": "Typo"}).json()["detail"]["code"] == "period_closed"


def test_bank_statement_import_matches_and_posts(kasha):
    c = client_for(kasha)
    bank, capital = acc(c, "1000"), acc(c, "3000")
    c.post("/api/journals", json={"date": D, "memo": "Capital", "lines": [
        {"account_id": bank["id"], "debit": 2_000_000}, {"account_id": capital["id"], "credit": 2_000_000}]})
    csv = (f"Date,Description,Money in,Money out\n{D},Capital deposit,\"2,000,000\",\n{D},SMS fee,,2500\n"
           f"{D},SMS fee,,2500\n").encode()
    up = c.post(f"/api/banking/{bank['id']}/import", content=csv, headers={"X-File-Name": "statement.csv", "Content-Type": "text/csv"}).json()
    assert (up["added"], up["skipped"], up["matched"]) == (2, 1, 1)  # the same line twice is kept once; the deposit matched
    again = c.post(f"/api/banking/{bank['id']}/import", content=csv, headers={"X-File-Name": "statement.csv", "Content-Type": "text/csv"}).json()
    assert again["added"] == 0
    lines = c.get(f"/api/banking/{bank['id']}/lines").json()
    assert [x["description"] for x in lines] == ["SMS fee"]
    posted = c.post(f"/api/bank-lines/{lines[0]['id']}/create", json={"account_id": acc(c, "6800")["id"]}).json()
    assert posted["status"] == "matched" and acc(c, "6800")["balance"] == 2_500
    summary = next(a for a in c.get("/api/banking").json() if a["id"] == bank["id"])
    assert summary["balance"] == summary["statement"] == 1_997_500 and summary["to_review"] == 0


def test_budgets_against_actuals(kasha):
    c = client_for(kasha)
    rent = acc(c, "6100")
    year = c.get("/api/reports/budgets").json()["year"]
    saved = c.put("/api/reports/budgets", json={"year": year, "account_id": rent["id"], "amounts": [100_000] * 12}).json()
    row = saved["rows"][0]
    assert row["budget_total"] == 1_200_000 and row["actual_total"] == 0 and len(saved["months"]) == 12
    assert c.put("/api/reports/budgets", json={"year": year, "account_id": acc(c, "1000")["id"], "amounts": [1] * 12}).status_code == 422


def test_staff_read_the_books_and_businesses_see_only_their_own(kasha, simba):
    c = client_for(kasha)
    hotel = customer(c)
    c.post("/api/invoices?approve=true", json={"contact_id": hotel["id"], "date": D, "lines": [
        {"description": "Platter", "unit_price": 50_000, "account_id": acc(c, "4000")["id"]}]})
    staff = client_for(kasha, role="member", email="olivier@kasha.rw", name="Olivier")
    assert len(staff.get("/api/invoices").json()["documents"]) == 1
    assert staff.post("/api/contacts", json={"kind": "customer", "name": "Mine"}).json()["detail"]["code"] == "bookkeepers_only"
    other = client_for(simba, email="boss@simba.rw")
    assert other.get("/api/invoices").json()["documents"] == [] and other.get("/api/contacts").json() == []
    assert other.get("/api/reports/dashboard").json()["receivables"]["open"] == 0
    dash = c.get("/api/reports/dashboard").json()
    assert dash["receivables"]["open"] == 50_000 and len(dash["months"]) == 12
