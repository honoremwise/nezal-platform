"""Demo Tasks for Sawa City (a supermarket) and Imena Telecom (a mobile network operator), both made up: a
workspace with an initiatives board and two team boards, six weeks of cards moving through the workflow (so the
analytics have something to show), blocked and late cards, comments, and OKRs with weekly check-ins.

Local machine only. Run the account service's seed-demo first: the same organization ids and emails are used.
"""

import random
import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select

from .auth import Person as Signed
from .db import tenant_session
from .models import Board, BoardMember, Business, Card, CardEvent, Checkin, Column, Comment, KeyResult, Lane, Objective
from .models import Person as Member
from .models import Workspace, utcnow
from .service import leaves, new_board

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")
EMAIL_DOMAIN = "demo.rw"
DAYS = 42

COMPANIES = [
    ("sawa-city", "Sawa City", {"owner": "Celestin Kayitare", "hr-manager": "Esperance Mukandoli", "sysadmin": "Yves Munyaneza",
                                "employee": "Gilbert Nsabimana", "shop-manager": "Jeannette Uwamahoro", "cashier": "Fabrice Iradukunda"},
     ["Marketing", "IT & Digital"],
     [("Open the Musanze branch", "on_track"), ("Mobile app for home delivery", "at_risk"), ("Loyalty card programme", "on_track"),
      ("New cold chain for dairy", "off_track"), ("Self-checkout pilot", "on_hold")]),
    ("imena-telecom", "Imena Telecom", {"owner": "Alain Rwigema", "hr-manager": "Clementine Mukeshimana",
                                        "sysadmin": "Patrick Habimana", "employee": "Aline Ingabire"},
     ["Network operations", "Customer experience"],
     [("4G coverage in the Northern Province", "on_track"), ("eSIM for all customers", "at_risk"),
      ("Mobile money merchant API", "on_track"), ("Call-centre self-service", "off_track"), ("Fibre to the home, Kigali", "on_hold")]),
]

WORK = {
    "Marketing": ["Design the Christmas flyer", "Radio advert for the new branch", "Price comparison with competitors",
                  "Instagram posts for December", "Photos of the new fresh section", "Customer survey on delivery",
                  "Banner for Kimironko branch", "Loyalty card leaflet", "Newsletter for November", "Sponsor the Kigali run"],
    "IT & Digital": ["Fix till printer at Remera", "Upgrade the stock server", "Payment app: MoMo refunds",
                     "Wi-Fi in the Musanze warehouse", "Backups for the POS database", "Laptop for the new accountant",
                     "Delivery app: order tracking", "Barcode scanners for Nyarutarama", "CCTV storage full", "Email on staff phones"],
    "Network operations": ["Replace battery at Musanze tower", "Fibre cut on the Huye route", "Upgrade core router firmware",
                           "New site survey in Rubavu", "Generator service, Nyagatare", "Capacity plan for Kigali CBD",
                           "Microwave link alignment", "Spare parts inventory", "Power audit at data centre", "Drive test in Rusizi"],
    "Customer experience": ["Rewrite the IVR menu", "Train agents on eSIM", "Reduce wait time on 456", "Survey after calls",
                            "WhatsApp support channel", "FAQ for data bundles", "Complaint dashboard", "Script for SIM swap",
                            "Kinyarwanda voice prompts", "Retail shop queue tickets"],
}
TAGS = ["urgent", "customer", "branch", "finance", "design", "network", "app", "training"]
OBJECTIVES = {
    "sawa-city": [("Grow sales in the North", [("Monthly sales in Musanze (M RWF)", "M RWF", 0, 60, 41), ("New loyalty members", "members", 0, 2000, 1150)]),
                  ("Delight our customers", [("Customer satisfaction", "%", 72, 90, 84), ("Deliveries on time", "%", 80, 97, 88)]),
                  ("Run a lean operation", [("Stock lost to expiry", "%", 4, 1.5, 2.6), ("Checkout wait (minutes)", "min", 9, 4, 5.5)])],
    "imena-telecom": [("Best network in the North", [("4G population coverage", "%", 61, 85, 74), ("Dropped calls", "%", 2.4, 1, 1.6)]),
                      ("Grow mobile money", [("Active merchants", "merchants", 3000, 6000, 4100), ("Monthly transactions (M)", "M", 9, 14, 10.2)]),
                      ("Customers come first", [("Net promoter score", "pts", 21, 40, 33), ("Calls answered in 30 s", "%", 55, 80, 71)])],
}


def org_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, slug)


def email(role: str, slug: str) -> str:
    return f"{role}@{slug}.{EMAIL_DOMAIN}"


def _at(day: date, rnd: random.Random) -> datetime:
    return datetime.combine(day, time(rnd.randint(7, 17), rnd.randint(0, 59)), tzinfo=timezone.utc)


def seed() -> list[tuple[str, int]]:
    results = []
    today = utcnow().date()
    for slug, name, people, team_boards, initiatives in COMPANIES:
        oid = org_id(slug)
        rnd = random.Random(f"tasks-{slug}")
        owner = Signed(user_id=uuid.uuid5(DEMO_NAMESPACE, email("owner", slug)), org_id=oid, org_slug=slug, org_name=name,
                       role="owner", name=people["owner"], email=email("owner", slug), locale="en", expires=0)
        with tenant_session(oid) as db:
            business = db.get(Business, oid)
            if business is None:
                business = Business(id=oid, slug=slug, name=name)
                db.add(business)
                db.flush()
            if db.scalar(select(Card.id).limit(1)) is not None:
                results.append((name, 0))
                db.commit()
                continue
            business.emails_enabled = False  # no demo emails to Mailpit
            for role, person in people.items():
                if not db.scalar(select(Member.id).where(Member.email == email(role, slug))):
                    db.add(Member(org_id=oid, email=email(role, slug), name=person,
                                  user_id=uuid.uuid5(DEMO_NAMESPACE, email(role, slug))))
            ws = db.scalar(select(Workspace).where(Workspace.name == "Company"))
            if ws is None:
                ws = Workspace(org_id=oid, name="Company", description="Everyone's work in one place.", position=0)
                db.add(ws)
                db.flush()
            boards = {b.name: b for b in db.scalars(select(Board).where(Board.workspace_id == ws.id))}
            if "Initiatives" not in boards:
                boards["Initiatives"] = new_board(db, owner, ws, "Initiatives", "initiatives", "The big pieces of work across teams.")
            for b in team_boards:
                if b not in boards:
                    boards[b] = new_board(db, owner, ws, b, "team", f"Day-to-day work of {b}.")
            staff = [r for r in people if r != "owner"]
            for b in boards.values():
                for role in people:
                    if not db.scalar(select(BoardMember.id).where(BoardMember.board_id == b.id, BoardMember.email == email(role, slug))):
                        db.add(BoardMember(org_id=oid, board_id=b.id, email=email(role, slug), name=people[role],
                                           role="manager" if role in ("owner", "hr-manager") else "member"))
            db.flush()

            seq = [0]

            def make(board: Board, title: str, born: date, path: list[tuple[Column, date]], lane: Lane, **extra) -> Card:
                seq[0] += 1
                created = _at(born, rnd)
                card = Card(org_id=oid, number=seq[0], board_id=board.id, column_id=path[0][0].id, lane_id=lane.id,
                            position=float(seq[0]), title=title, type_key=extra.pop("type_key", board.card_types[0]["key"]),
                            created_by=people["owner"], created_at=created, column_since=created, assignees=[], tags=[],
                            checklist=[], is_archived=False, **extra)
                db.add(card)
                db.flush()
                db.add(CardEvent(org_id=oid, card_id=card.id, board_id=board.id, kind="created", to_column_id=path[0][0].id,
                                 data={}, by_name=people["owner"], at=created))
                prev, when = path[0][0], created
                for col, day in path[1:]:
                    when = max(_at(day, rnd), when + timedelta(hours=1))
                    db.add(CardEvent(org_id=oid, card_id=card.id, board_id=board.id, kind="moved", from_column_id=prev.id,
                                     to_column_id=col.id, data={}, by_name=people[rnd.choice(staff)], at=when))
                    if col.stage in ("in_progress", "done") and card.started_at is None:
                        card.started_at = when
                    card.done_at = when if col.stage == "done" else None
                    card.column_id, card.column_since, prev = col.id, when, col
                card.updated_at = when
                return card

            # Initiatives
            ib = boards["Initiatives"]
            icols = leaves(list(db.scalars(select(Column).where(Column.board_id == ib.id).order_by(Column.position))))
            ilane = db.scalar(select(Lane).where(Lane.board_id == ib.id))
            parents = []
            for i, (title, health) in enumerate(initiatives):
                born = today - timedelta(days=DAYS - i)
                path = [(icols[0], born)] + ([(icols[1], born + timedelta(days=3))] if health != "on_hold" else [])
                c = make(ib, title, born, path, ilane, type_key="initiative" if i % 3 else "goal", health=health,
                         start_date=born + timedelta(days=3), due_date=today + timedelta(days=20 + 15 * i),
                         owner_email=email(rnd.choice(["owner", "hr-manager", "sysadmin"]), slug), priority="high")
                c.description = f"<p>{title}: the work behind it is on the team boards. Progress comes from those cards.</p>"
                parents.append(c)

            # Team boards: six weeks of flow
            made = 0
            for bname in team_boards:
                b = boards[bname]
                cols = leaves(list(db.scalars(select(Column).where(Column.board_id == b.id).order_by(Column.position))))
                lanes = list(db.scalars(select(Lane).where(Lane.board_id == b.id).order_by(Lane.position)))
                backlog, ready, doing, review, done = cols
                titles = WORK[bname]
                for n in range(34):
                    born = today - timedelta(days=rnd.randint(2, DAYS))
                    title = f"{titles[n % len(titles)]}" + (f" ({n // len(titles) + 1})" if n >= len(titles) else "")
                    path = [(backlog, born)]
                    day = born
                    target = rnd.choices(["backlog", "ready", "doing", "review", "done"], [8, 10, 14, 8, 60])[0]
                    for col in (ready, doing, review, done):
                        if target == "backlog":
                            break
                        day = min(today, day + timedelta(days=rnd.choice([0, 1, 1, 2, 3, 4, 6])))
                        path.append((col, day))
                        if col.name.lower().startswith(target[:4]) or (target == "ready" and col is ready):
                            break
                    lane = lanes[1] if rnd.random() < 0.1 else lanes[0]
                    who_ = rnd.sample(staff, k=rnd.choice([1, 1, 2]))
                    c = make(b, title, born, path, lane, type_key=rnd.choice(["task", "task", "task", "bug", "improvement", "request"]),
                             priority=rnd.choice(["normal", "normal", "high", "low", "critical"]),
                             due_date=born + timedelta(days=rnd.randint(5, 25)) if rnd.random() < 0.7 else None,
                             parent_id=rnd.choice(parents).id if rnd.random() < 0.6 else None, size=rnd.choice([1, 2, 3, 5, 8]))
                    c.assignees = [email(r, slug) for r in who_]
                    c.tags = rnd.sample(TAGS, k=rnd.choice([0, 1, 2]))
                    c.checklist = [{"id": f"i{k}", "text": t, "done": rnd.random() < 0.6}
                                   for k, t in enumerate(["Agree the scope", "Do the work", "Check with the team"][:rnd.choice([0, 2, 3])])]
                    if target in ("doing", "review") and rnd.random() < 0.25:
                        c.blocked_reason = rnd.choice(["Waiting for the supplier's quote", "Needs approval from finance",
                                                       "Waiting for spare parts"])
                    if rnd.random() < 0.4:
                        db.add(Comment(org_id=oid, card_id=c.id, author_email=email(who_[0], slug), author_name=people[who_[0]],
                                       body=rnd.choice(["<p>Started on this today.</p>", "<p>Done my part, please review.</p>",
                                                        "<p>I need the photos before Friday.</p>"]),
                                       created_at=c.created_at + timedelta(days=1)))
                    made += 1
            # Card order in each cell
            for b in boards.values():
                cells: dict = {}
                for c in db.scalars(select(Card).where(Card.board_id == b.id).order_by(Card.created_at.desc())):
                    cells.setdefault((c.column_id, c.lane_id), []).append(c)
                for row in cells.values():
                    for i, c in enumerate(row):
                        c.position = float(i)
            business.card_seq = seq[0]

            # OKRs with weekly check-ins
            q_start = date(today.year, ((today.month - 1) // 3) * 3 + 1, 1)
            q_end = (date(q_start.year + (q_start.month + 2) // 12, (q_start.month + 2) % 12 + 1, 1) - timedelta(days=1))
            for i, (title, krs) in enumerate(OBJECTIVES[slug]):
                o = Objective(org_id=oid, workspace_id=ws.id, title=title, period=f"{today.year} Q{(today.month - 1) // 3 + 1}",
                              start_date=q_start, end_date=q_end, position=i, owner_email=email(["owner", "hr-manager", "sysadmin"][i], slug))
                db.add(o)
                db.flush()
                for k, (kt, unit, start, target, now_value) in enumerate(krs):
                    kr = KeyResult(org_id=oid, objective_id=o.id, title=kt, unit=unit, start_value=start, target_value=target,
                                   current_value=now_value, position=k, owner_email=o.owner_email)
                    db.add(kr)
                    db.flush()
                    weeks = max(1, (today - q_start).days // 7)
                    for w in range(weeks + 1):
                        share = w / weeks
                        value = start + (now_value - start) * share + (target - start) * rnd.uniform(-0.04, 0.04) * (0 < w < weeks)
                        db.add(Checkin(org_id=oid, key_result_id=kr.id, value=round(value, 2), by_name=people["owner"],
                                       at=_at(q_start + timedelta(days=7 * w), rnd)))
                # The first initiatives move these key results
                if i < len(parents):
                    parents[i].key_result_id = kr.id
            db.commit()
            results.append((name, made + len(parents)))
    return results
