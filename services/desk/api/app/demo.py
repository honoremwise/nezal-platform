"""Demo service desks for Sawa City (a supermarket) and Imena Telecom (a mobile network operator), both made up:
agents, approvers for mission money, help articles and three weeks of tickets in every state.

Local machine only. Run the account service's seed-demo first: the same organization ids and emails are used.
"""

import random
import uuid
from datetime import timedelta

from sqlalchemy import select, text

from . import service
from .db import owner_engine, tenant_session
from .models import Agent, Article, Business, Desk, FundingAccount, RequestType, Supplier, Ticket, utcnow
from .setup import add_missing_types, starter_desks

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")
EMAIL_DOMAIN = "demo.rw"
DAYS = 21


def org_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, slug)


def email(role: str, slug: str) -> str:
    return f"{role}@{slug}.{EMAIL_DOMAIN}"


# slug, name, people (role key, name), customer names
COMPANIES = [
    ("sawa-city", "Sawa City", {"owner": "Celestin Kayitare", "hr-manager": "Esperance Mukandoli",
                                "sysadmin": "Yves Munyaneza", "employee": "Gilbert Nsabimana",
                                "shop-manager": "Jeannette Uwamahoro", "cashier": "Fabrice Iradukunda"}),
    ("imena-telecom", "Imena Telecom", {"owner": "Alain Rwigema", "hr-manager": "Clementine Mukeshimana",
                                        "sysadmin": "Patrick Habimana", "employee": "Aline Ingabire"}),
]

CUSTOMERS = [("Jean Pierre Ndayishimiye", "jp.ndayishimiye@example.rw"), ("Chantal Uwimana", "chantal.u@example.rw"),
             ("Didier Kamanzi", "didier.kamanzi@example.rw"), ("Sarah Mutesi", "sarah.mutesi@example.rw"),
             ("Emmanuel Gasana", "e.gasana@example.rw"), ("Grace Ishimwe", "grace.ishimwe@example.rw")]

CUSTOMER_ISSUES = {
    "sawa-city": [("Charged twice for my shopping", "Payment", "My MoMo was charged twice for 12,400 RWF at the Kimironko branch."),
                  ("Expired yoghurt on the shelf", "Complaint", "I found yoghurt past its date at the Remera branch this morning."),
                  ("Do you deliver to Kicukiro?", "Question", "I would like groceries delivered every Saturday."),
                  ("Delivery did not arrive", "Order or delivery", "My order from yesterday evening never arrived."),
                  ("Cashier was very helpful", "Question", "I want to thank the cashier at Nyarutarama for her help.")],
    "imena-telecom": [("No network in Musanze since morning", "Complaint", "No calls or data around Musanze town since 7 am."),
                      ("Bundle bought but not received", "Payment", "I paid 2,000 RWF for a data bundle and got nothing."),
                      ("How do I change my SIM to eSIM?", "Question", "My new phone uses eSIM. What do I bring?"),
                      ("Mobile money transfer stuck", "Payment", "A transfer of 50,000 RWF shows pending for two days."),
                      ("Slow internet at home", "Complaint", "The home internet is very slow every evening.")],
}

IT_ISSUES = [("Laptop will not start", {"what_is_not_working": "Laptop", "who_is_affected": "Just me"}),
             ("Printer on the 2nd floor is jammed", {"what_is_not_working": "Printer", "who_is_affected": "My team"}),
             ("Email not syncing on my phone", {"what_is_not_working": "Email", "who_is_affected": "Just me"}),
             ("Internet down in the warehouse", {"what_is_not_working": "Internet", "who_is_affected": "Everyone"})]

MISSIONS = [("Musanze", "Visit the new branch and train the staff", 3, 135_000, "Bus"),
            ("Huye", "Meet suppliers of fresh produce", 2, 90_000, "Company car"),
            ("Rubavu", "Supervise the opening of the lakeside shop", 4, 180_000, "Bus"),
            ("Nairobi", "Regional partners meeting", 3, 650_000, "Flight")]

ARTICLES = [
    ("How to reset your Nezal password", "staff", "Open the sign-in page, choose “Forgot password”, and follow the link we email you. "
     "The link works for one hour. If no email arrives, check your spam folder, then raise a request with IT support."),
    ("Asking for mission money", "staff", "Choose “Mission money” under Finance and travel. Give the destination, the dates, "
     "the days of allowance and the amount. Your manager approves first, then Finance. Money is paid to the MoMo number or "
     "bank account you give, usually within two working days after the last approval."),
    ("Connecting to the office Wi-Fi", "staff", "Choose the network named after the company, then sign in with your work email "
     "and password. Visitors use the guest network; ask reception for the day's code."),
    ("Opening hours and branches", "customers", "Our branches are open every day from 7:30 to 21:00, and from 9:00 to 20:00 on "
     "public holidays. Find your nearest branch in the list at the entrance of any shop or ask us here."),
    ("Refunds and returns", "customers", "Bring the item with its receipt within 7 days. Food that is past its date is always "
     "refunded. A payment taken twice is refunded to the same MoMo number or card within 3 working days."),
    ("How to follow your request", "all", "After you write to us you get an email with a link. Open it to read our answers, "
     "write back, and tell us how we did once it is solved."),
]


def seed() -> list[tuple[str, int]]:
    results = []
    for slug, name, people in COMPANIES:
        oid = org_id(slug)
        rnd = random.Random(slug)
        with tenant_session(oid) as db:
            business = db.get(Business, oid)
            if business is None:
                business = Business(id=oid, slug=slug, name=name, support_email=f"support@{slug}.{EMAIL_DOMAIN}")
                db.add(business)
                db.flush()
                starter_desks(db, oid)
            add_missing_types(db, oid)
            _payees(db, oid)
            if db.scalar(select(Ticket.id).limit(1)) is not None:
                results.append((name, 0))
                db.commit()
                continue
            emails_on, business.emails_enabled = business.emails_enabled, False  # no demo emails to Mailpit
            desks = {d.name: d for d in db.scalars(select(Desk))}
            it, finance, care = desks["IT support"], desks["Finance and travel"], desks["Customer care"]
            # Agents: the system administrator works IT; HR and the owner Finance; the shop manager customer care.
            team = [(it, "sysadmin", "lead"), (finance, "hr-manager", "lead"), (care, "sysadmin", "agent")]
            team.append((care, "shop-manager" if "shop-manager" in people else "hr-manager", "lead"))
            for desk, role, level in team:
                if not any(a.email == email(role, slug) for a in desk.agents):
                    desk.agents.append(Agent(org_id=oid, email=email(role, slug), name=people[role], role=level))
            mission = db.scalar(select(RequestType).where(RequestType.desk_id == finance.id, RequestType.name == "Mission money"))
            mission.approvers = [{"email": email("hr-manager", slug), "name": people["hr-manager"]},
                                 {"email": email("owner", slug), "name": people["owner"]}]
            for title, audience, body in ARTICLES:
                db.add(Article(org_id=oid, title=title, body=body, audience=audience, status="published",
                               views=rnd.randint(3, 120), helpful=rnd.randint(0, 20), not_helpful=rnd.randint(0, 3),
                               updated_by=people["sysadmin"]))
            db.flush()
            count = _tickets(db, rnd, slug, people, it, finance, care, mission)
            business.emails_enabled = emails_on
            db.commit()
            _move_messages(oid)
            results.append((name, count))
    return results


SUPPLIERS = [
    ("Kigali Office Supplies Ltd", "supplier", "Bank of Kigali", "000400012345", None, "101234567"),
    ("Akagera Fuel Station", "supplier", "Equity Bank", "4002100567", None, "102345678"),
    ("Inyange Catering", "supplier", "I&M Bank", "2003000456", "0788300400", "103456789"),
    ("Musanze Car Hire", "supplier", None, None, "0788555123", "104567890"),
    ("Jean Uwimana", "beneficiary", None, None, "0788123456", None),
    ("Aline Mukamana", "beneficiary", "Bank of Kigali", "000400098765", "0788654321", None),
]
ACCOUNTS = [("Main account", "000400011111", "RWF", 25_000_000), ("Petty cash", None, "RWF", 1_500_000),
            ("Projects budget", "000400022222", "RWF", None)]


def _payees(db, oid: uuid.UUID) -> None:
    """Suppliers, beneficiaries and funding accounts to pick from on payment requests (added once)."""
    if db.scalar(select(Supplier.id).limit(1)) is None:
        for name, kind, bank, account, momo, tin in SUPPLIERS:
            db.add(Supplier(org_id=oid, name=name, kind=kind, bank_name=bank, account_number=account, momo_number=momo,
                            tin=tin, is_active=True))
    if db.scalar(select(FundingAccount.id).limit(1)) is None:
        for name, number, currency, budget in ACCOUNTS:
            db.add(FundingAccount(org_id=oid, name=name, number=number, currency=currency, is_active=True, budget=budget,
                                  budget_year=utcnow().year if budget else None))
    db.flush()


SHIFTS: dict[uuid.UUID, timedelta] = {}  # ticket -> how far back its messages go (done as the owner, see _move_messages)


def _at(t: Ticket, when) -> None:
    """Move a ticket and its deadlines back in time, as if it had been raised then (its messages follow later)."""
    shift = utcnow() - when
    for name in ("created_at", "updated_at", "respond_by", "resolve_by", "paused_at", "first_response_at",
                 "resolved_at", "closed_at"):
        if getattr(t, name) is not None:
            setattr(t, name, getattr(t, name) - shift)
    SHIFTS[t.id] = shift


def _move_messages(oid: uuid.UUID) -> None:
    """Messages are never changed by the app (it may only add them); the demo moves them back as the table owner."""
    with owner_engine().begin() as conn:
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
        for ticket_id, shift in SHIFTS.items():
            conn.execute(text("UPDATE messages SET created_at = created_at - make_interval(secs => :s) WHERE ticket_id = :t"),
                         {"s": shift.total_seconds(), "t": ticket_id})
    SHIFTS.clear()


def _tickets(db, rnd: random.Random, slug: str, people: dict, it: Desk, finance: Desk, care: Desk, mission: RequestType) -> int:
    staff = [(people[r], email(r, slug)) for r in ("employee", "cashier", "shop-manager") if r in people] or \
            [(people["employee"], email("employee", slug))]
    it_agent = it.agents[0]
    care_agents = care.agents
    trouble = db.scalar(select(RequestType).where(RequestType.desk_id == it.id, RequestType.name == "Something is not working"))
    now = utcnow()
    made = 0
    for day in range(DAYS, -1, -1):
        when = now - timedelta(days=day, hours=rnd.randint(1, 8))
        # Customers write in most days.
        for _ in range(rnd.choice([0, 1, 1, 2])):
            subject, category, body = rnd.choice(CUSTOMER_ISSUES[slug])
            cname, cmail = rnd.choice(CUSTOMERS)
            cat = next((c.id for c in care.categories if c.name == category), None)
            t = service.new_ticket(db, care, subject=subject, body=body, requester_email=cmail, requester_name=cname,
                                   requester_user_id=None, source=rnd.choice(["web", "email"]), category_id=cat,
                                   priority=rnd.choice(["normal", "normal", "high", "urgent", "low"]))
            _work(db, rnd, t, rnd.choice(care_agents), day, when)
            made += 1
        # Staff ask IT for help a few times a week.
        if rnd.random() < 0.6:
            subject, answers = rnd.choice(IT_ISSUES)
            sname, smail = rnd.choice(staff)
            t = service.new_ticket(db, it, subject=subject, body="Please help.", requester_email=smail, requester_name=sname,
                                   requester_user_id=uuid.uuid5(DEMO_NAMESPACE, smail), source="portal", rtype=trouble,
                                   answers=service.check_answers(trouble, answers))
            _work(db, rnd, t, it_agent, day, when)
            made += 1
        # Mission money every few days: approved, declined, or still waiting.
        if day % 4 == 0:
            dest, purpose, days, amount, travel = rnd.choice(MISSIONS)
            start = (when + timedelta(days=5)).date()
            answers = service.check_answers(mission, {
                "destination": dest, "purpose_of_the_mission": purpose,
                "dates": {"from": start.isoformat(), "to": (start + timedelta(days=days - 1)).isoformat()},
                "days_of_allowance": days, "amount_requested": amount // days, "transport": travel,
                "hotel_needed": True, "paid_to_momo_or_bank_account": "MoMo 078 000 0000"})
            sname, smail = staff[0]
            t = service.new_ticket(db, finance, subject=f"Mission to {dest}", body=None, requester_email=smail,
                                   requester_name=sname, requester_user_id=uuid.uuid5(DEMO_NAMESPACE, smail),
                                   source="portal", rtype=mission, answers=answers)
            if day > 2:
                service.decide(db, t, t.approvals[0]["email"], t.approvals[0]["name"], True, None)
                if day == 8:
                    service.decide(db, t, t.approvals[1]["email"], t.approvals[1]["name"], False,
                                   "Please combine it with the Huye trip next week.")
                else:
                    service.decide(db, t, t.approvals[1]["email"], t.approvals[1]["name"], True, "Approved.")
                    _work(db, rnd, t, finance.agents[0], day, when, money=True)
            if t.id not in SHIFTS:  # declined, or still waiting for approval
                _at(t, when)
            made += 1
        db.flush()
    return made + _payments(db, slug, people, finance, staff[0])


def _payments(db, slug: str, people: dict, finance: Desk, requester: tuple[str, str]) -> int:
    """Payment requests: one paid, one waiting for the owner, one sent back for a change."""
    payment = db.scalar(select(RequestType).where(RequestType.desk_id == finance.id, RequestType.name == "Payment request"))
    if payment is None:
        return 0
    payment.approvers = [{"email": email("hr-manager", slug), "name": people["hr-manager"]},
                         {"email": email("owner", slug), "name": people["owner"],
                          "when": {"field": "amounts", "op": "gt", "value": "200000"}}]
    main = db.scalar(select(FundingAccount).where(FundingAccount.name == "Main account"))
    sname, smail = requester
    made = 0
    for days_ago, supplier, motif, lines, outcome in (
        (6, "Kigali Office Supplies Ltd", "Paper and ink for the quarter", [("Paper, 40 reams", 220000), ("Printer ink", 95000)], "paid"),
        (1, "Inyange Catering", "Lunch for the staff training", [("Lunch, 35 people", 210000), ("Drinks", 52500)], "waiting"),
        (0, "Musanze Car Hire", "Car for the Musanze field visit", [("Car, 3 days", 150000), ("Driver allowance", 30000)], "changes"),
    ):
        s = db.scalar(select(Supplier).where(Supplier.name == supplier))
        answers = service.check_answers(payment, {
            "payment_kind": "Paying someone", "source_of_funds": str(main.id), "motif": motif, "payee": {"id": str(s.id)},
            "destination": service.payee_detail(s), "amounts": [{"description": d, "amount": a} for d, a in lines]}, db=db)
        t = service.new_ticket(db, finance, subject=f"Pay {supplier}", body=None, requester_email=smail, requester_name=sname,
                               requester_user_id=uuid.uuid5(DEMO_NAMESPACE, smail), source="portal", rtype=payment, answers=answers)
        first = t.approvals[0]
        if outcome == "changes":
            service.decide(db, t, first["email"], first["name"], False, "Please add the fuel; the hire price is without it.",
                           changes=True)
        else:
            service.decide(db, t, first["email"], first["name"], True, None)
            if outcome == "paid":
                service.decide(db, t, t.approvals[1]["email"], t.approvals[1]["name"], True, "Approved.")
                _work(db, random.Random(supplier), t, finance.agents[0], days_ago, utcnow() - timedelta(days=days_ago), money=True)
                paid_on = (utcnow() - timedelta(days=days_ago - 1)).date()
                t.payment = {**(t.payment or {}), "paid": {"on": paid_on.isoformat(), "method": "bank", "reference": "BK-TRX-20418",
                                                           "by": finance.agents[0].name, "by_email": finance.agents[0].email,
                                                           "at": utcnow().isoformat()}}
        if t.id not in SHIFTS:
            _at(t, utcnow() - timedelta(days=days_ago, hours=2))
        made += 1
    db.flush()
    return made


def _work(db, rnd: random.Random, t: Ticket, agent: Agent, day: int, when, money: bool = False) -> None:
    """What happened to the ticket: older ones were answered and mostly solved; recent ones are still open."""
    if day == 0 and rnd.random() < 0.6:
        _at(t, when)  # raised today, nobody has looked at it yet
        return
    service.assign(db, t, agent, agent.name)
    answer = ("The money is on its way to the account you gave." if money else
              rnd.choice(["Thank you, we are looking into it.", "Sorry about this. We are checking with the branch.",
                          "Could you tell us the time and the branch?", "We have fixed it; please check on your side."]))
    service.reply(db, t, author_kind="agent", name=agent.name, email=agent.email, body=answer)
    if day >= 2 and rnd.random() < 0.85:
        service.set_status(db, t, "resolved", agent.name)
        if day >= 4:
            service.set_status(db, t, "closed", "Nezal")
            if rnd.random() < 0.7:
                t.rating = rnd.choice([5, 5, 4, 4, 3, 2])
    elif rnd.random() < 0.3:
        service.set_status(db, t, "waiting", agent.name)
    _at(t, when)
    # Late answers now and then, so the reports show missed deadlines.
    if t.first_response_at:
        t.first_response_at = t.created_at + timedelta(minutes=rnd.choice([10, 25, 45, 90, 300, 600]))
        t.respond_breached = t.first_response_at > t.respond_by
    if t.resolved_at:
        t.resolved_at = t.created_at + timedelta(hours=rnd.choice([1, 3, 6, 20, 30, 80]))
        t.resolve_breached = t.resolved_at > t.resolve_by
        if t.closed_at:
            t.closed_at = t.resolved_at + timedelta(days=1)

