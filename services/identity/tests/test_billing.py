"""Billing: invoice 5 days before the due date, overdue reminder, lock after 5 days of grace, manual payment."""

from datetime import date, datetime, time

from sqlalchemy import select

from app import billing, mailer
from app.models import Invoice, Organization, PricePlan, PriceTier, Subscription

from .conftest import admin_signed_in, csrf_of, enter_code, make_user, sign_in

DUE = date(2030, 3, 10)


def at(day: date, hour: int = 12) -> datetime:
    """A moment on that day in Nezal's time zone."""
    return datetime.combine(day, time(hour), tzinfo=billing.end_of_day(day).tzinfo)


def price(db, code, *tiers, model="per_user_range", period="month", currency="RWF") -> PricePlan:
    plan = PricePlan(application_code=code, name="Standard", model=model, currency=currency, period=period,
                     is_public=True, position=0)
    plan.tiers = [PriceTier(min_users=low, max_users=high, amount=amount) for low, high, amount in tiers]
    db.add(plan)
    db.commit()
    return plan


def billed_company(db, apps=("pos",)) -> Organization:
    make_user(db, apps=apps)  # aline@umucyo.rw owns "Umucyo Pharmacy"
    org = db.scalar(select(Organization))
    org.billing_due_at = billing.end_of_day(DUE)
    for sub in org.subscriptions:
        sub.status = "trial"
    db.commit()
    return org


def subjects(to="aline@umucyo.rw"):
    return [m["Subject"] for m in mailer.OUTBOX if m["To"] == to]


def test_the_whole_timeline(client, db):
    price(db, "pos", (1, 10, 10000), (11, None, 8000))
    org = billed_company(db)

    # 6 days before: too early.
    assert billing.run_billing(db, at(date(2030, 3, 4)))["issued"] == 0

    # 5 days before: the invoice goes out, once.
    assert billing.run_billing(db, at(date(2030, 3, 5)))["issued"] == 1
    assert billing.run_billing(db, at(date(2030, 3, 6)))["issued"] == 0
    invoice = db.scalar(select(Invoice))
    assert invoice.total == 10000 and invoice.currency == "RWF" and invoice.number.startswith("NZ-2030-")
    assert billing.local_date(invoice.period_end) == date(2030, 4, 10)
    assert any("10,000 RWF due on 10/03/2030" in s for s in subjects())

    # Due date passes: an overdue reminder, but the applications keep working.
    assert billing.run_billing(db, at(date(2030, 3, 11)))["overdue"] == 1
    assert billing.run_billing(db, at(date(2030, 3, 12)))["overdue"] == 0
    db.expire_all()
    assert all(s.status == "past_due" for s in org.subscriptions)
    assert org.locked_at is None and org.can_use("pos", at(date(2030, 3, 15)))

    # Last day of grace: still open. The day after: locked, and told so.
    assert billing.run_billing(db, at(date(2030, 3, 15)))["locked"] == 0
    assert billing.run_billing(db, at(date(2030, 3, 16)))["locked"] == 1
    db.expire_all()
    assert org.locked_at is not None and not org.can_use("pos") and org.current_applications() == []
    assert "Access paused for Umucyo Pharmacy" in subjects()

    # The owner sees why.
    sign_in(client)
    enter_code(client)
    home = client.get("/home?stay=1").text
    assert "paused because an invoice is unpaid" in home and "pos.umucyo-pharmacy" not in home

    # A super admin confirms the payment: unlocked, trial over, next payment a month later.
    client.cookies.clear()
    admin_signed_in(client, db)
    form = csrf_of(client, f"/admin/invoices/{invoice.id}")
    done = client.post(f"/admin/invoices/{invoice.id}/paid", data={"csrf": form, "reference": "MOMO-123"},
                       follow_redirects=False)
    assert done.status_code == 303
    db.expire_all()
    assert invoice.status == "paid" and invoice.paid_reference == "MOMO-123"
    assert org.locked_at is None and org.can_use("pos")
    assert all(s.status == "active" for s in org.subscriptions)
    assert billing.local_date(org.billing_due_at) == date(2030, 4, 10)
    assert "Payment received: Nezal invoice " + invoice.number in subjects()

    # Next month's invoice follows the same rules.
    assert billing.run_billing(db, at(date(2030, 4, 5)))["issued"] == 1


def test_one_invoice_for_all_applications_priced_by_people(client, db):
    price(db, "pos", (1, None, 50000), model="per_business")
    price(db, "hr", (1, 10, 1000), (11, None, 800))
    billed_company(db, apps=("pos", "hr"))
    billing.run_billing(db, at(date(2030, 3, 5)))
    invoices = db.scalars(select(Invoice)).all()
    assert len(invoices) == 1
    assert sorted(line.application_code for line in invoices[0].lines) == ["hr", "pos"]
    assert invoices[0].total == 50000 + 1000  # one person: one HR user at 1,000


def test_applications_without_a_price_are_not_invoiced(client, db):
    org = billed_company(db)
    assert billing.charges_for(db, org) == []
    assert billing.run_billing(db, at(date(2030, 3, 9)))["issued"] == 0


def test_cancelling_a_wrong_invoice_lets_billing_send_a_corrected_one(client, db):
    plan = price(db, "pos", (1, None, 9999), model="per_business")
    org = billed_company(db)
    billing.run_billing(db, at(date(2030, 3, 16)))  # issued, overdue and locked in one go
    db.expire_all()
    assert org.locked_at is not None
    wrong = db.scalar(select(Invoice))

    admin_signed_in(client, db)
    form = csrf_of(client, f"/admin/invoices/{wrong.id}")
    client.post(f"/admin/invoices/{wrong.id}/void", data={"csrf": form})
    db.expire_all()
    assert wrong.status == "void" and org.locked_at is None

    plan.tiers[0].amount = 5000
    db.commit()
    billing.run_billing(db, at(date(2030, 3, 16)))
    corrected = db.scalar(select(Invoice).where(Invoice.status == "open"))
    assert corrected.total == 5000 and corrected.number != wrong.number


def test_admin_pages_and_due_date(client, db):
    price(db, "pos", (1, None, 20000), model="per_business")
    org = billed_company(db)
    billing.run_billing(db, at(date(2030, 3, 5)))
    admin_signed_in(client, db)
    assert "Umucyo Pharmacy" in client.get("/admin/invoices").text
    company = client.get(f"/admin/companies/{org.id}").text
    assert "Next payment due 10/03/2030" in company and "20,000 RWF" in company

    form = csrf_of(client, f"/admin/companies/{org.id}")
    client.post(f"/admin/companies/{org.id}/billing", data={"csrf": form, "due_on": ""})
    db.expire_all()
    assert org.billing_due_at is None  # no more automatic invoices
    run = client.post("/admin/billing/run", data={"csrf": csrf_of(client, "/admin/invoices")}, follow_redirects=False)
    assert run.status_code == 303


def test_billing_emails_exist_in_every_language():
    from app import i18n

    for lang in i18n.LANGUAGES:
        t = i18n.translator(lang)
        for key in ("invoice", "overdue", "locked", "paid"):
            body = t(f"email.{key}.body", name="A", org="B", pay="C", link="D", grace=5, number="NZ-1", total="1 RWF",
                     due="1/1", lock="6/1", start="1/1", end="1/2", lines="- x", next="1/2",
                     invoice_line="E")
            assert "NZ-1" in body or key == "paid" and "1 RWF" in body
            assert "\n\nE\n\n" in body  # the link to view or print the invoice


def test_each_application_is_priced_for_the_people_who_may_open_it(client, db):
    """Owners count for every application; others for those they were given; everyone for HR (self-service)."""
    from app.models import Membership, User

    price(db, "pos", (1, None, 10000))
    price(db, "hr", (1, None, 1000))
    org = billed_company(db, apps=("pos", "hr"))
    for email, apps in (("cashier@umucyo.rw", "pos"), ("nurse@umucyo.rw", ""), ("clerk@umucyo.rw", "pos:manager")):
        user = User(email=email, full_name=email.split("@")[0].title(), password_hash="x")
        db.add(user)
        db.flush()
        db.add(Membership(user_id=user.id, organization_id=org.id, role="member", applications=apps))
    db.commit()
    db.refresh(org)
    assert (billing.accounts_for(org, "pos"), billing.accounts_for(org, "hr")) == (3, 4)
    charges = {c.application_code: (c.users, c.amount) for c in billing.charges_for(db, org)}
    assert charges == {"pos": (3, 30000), "hr": (4, 4000)}
    estimate = billing.estimate(db, org)
    assert [(r["code"], r["users"], r["amount"]) for r in estimate["rows"]] == [("hr", 4, 4000), ("pos", 3, 30000)]
    assert estimate["totals"] == [{"currency": "RWF", "amount": 34000, "text": "34,000 RWF"}]
    sign_in(client)
    enter_code(client)
    page = client.get("/team").text
    assert "Expected monthly cost" in page and "34,000 RWF" in page and "data-people-search" in page


def test_paid_for_means_active_and_past_any_free_trial(client, db):
    from datetime import timedelta

    from app.models import utcnow

    org = billed_company(db)
    sub = org.subscriptions[0]
    assert not org.paid_for("pos")  # trial
    sub.status = "active"
    assert org.paid_for("pos")
    sub.free_until = utcnow() + timedelta(days=3)  # an owner's free trial not over yet
    assert not org.paid_for("pos")
    sub.free_until, sub.status = None, "past_due"
    assert not org.paid_for("pos") and not org.paid_for("hr")
