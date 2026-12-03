"""Demo Projects for Sawa City (a supermarket) and Imena Telecom (a mobile network operator), both made up: teams,
projects with sections and tasks (some done, some late, some due soon), subtasks, dependencies, comments, status
updates, a portfolio, and goals with their updates.

Local machine only. Run the account service's seed-demo first: the same organization ids and emails are used.
"""

import random
import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select

from .db import tenant_session
from .models import (
    COLORS,
    Business,
    Goal,
    GoalProject,
    GoalUpdate,
    Person,
    Portfolio,
    PortfolioProject,
    Project,
    ProjectMember,
    Section,
    StatusUpdate,
    Story,
    Task,
    TaskDependency,
    Team,
    utcnow,
)

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")
EMAIL_DOMAIN = "demo.rw"

PEOPLE = {
    "sawa-city": {"owner": "Celestin Kayitare", "hr-manager": "Esperance Mukandoli", "sysadmin": "Yves Munyaneza",
                  "employee": "Gilbert Nsabimana", "shop-manager": "Jeannette Uwamahoro", "cashier": "Fabrice Iradukunda"},
    "imena-telecom": {"owner": "Alain Rwigema", "hr-manager": "Clementine Mukeshimana", "sysadmin": "Patrick Habimana",
                      "employee": "Aline Ingabire"},
}
NAMES = {"sawa-city": "Sawa City", "imena-telecom": "Imena Telecom"}

# team -> projects: (name, sections, status, [(task, section index, subtasks)])
PLANS = {
    "sawa-city": {
        "Marketing": [
            ("Christmas campaign", ["Ideas", "Planning", "In production", "Live"], "on_track", [
                ("Choose the campaign theme", 3, []), ("Book radio slots on KT Radio", 2, ["Get three quotes", "Sign the contract"]),
                ("Design the flyer", 2, ["Draft", "Review with the shop managers", "Send to the printer"]),
                ("Photos of the gift baskets", 1, []), ("Instagram posts for December", 1, ["Write captions", "Schedule posts"]),
                ("Price tags for the promotion", 0, []), ("Banner for the Kimironko branch", 1, []), ("Measure the results", 0, [])]),
            ("Loyalty card launch", ["To do", "Doing", "Done"], "at_risk", [
                ("Choose the card supplier", 2, []), ("Rules for the points", 2, ["Draft the rules", "Legal check"]),
                ("Train the cashiers", 1, ["Training slides", "Session at Remera", "Session at Nyarutarama"]),
                ("Connect the cards to the tills", 1, []), ("Leaflet for customers", 0, []), ("Launch day at Kimironko", 0, [])]),
        ],
        "Operations": [
            ("Open the Musanze branch", ["Planning", "Build", "Launch", "After launch"], "on_track", [
                ("Sign the lease", 1, []), ("Hire the branch team", 1, ["Advertise the jobs", "Interviews", "Offers"]),
                ("Fit out the shop", 1, ["Shelves", "Cold room", "Tills"]), ("Stock the first order", 2, []),
                ("Opening day", 2, []), ("Customer survey after a month", 3, [])]),
            ("New cold chain for dairy", ["To do", "Doing", "Done"], "off_track", [
                ("Temperature loggers in every fridge", 1, []), ("Contract with the dairy cooperative", 0, []),
                ("Refrigerated van", 0, ["Compare offers", "Finance approval"]), ("Daily checks list", 2, [])]),
        ],
    },
    "imena-telecom": {
        "Network": [
            ("4G in the Northern Province", ["Survey", "Build", "Test", "Live"], "on_track", [
                ("Site survey Musanze", 3, []), ("Site survey Burera", 1, []), ("Tower at Kinigi", 1, ["Foundations", "Mast", "Power"]),
                ("Microwave links", 1, []), ("Drive test", 2, []), ("Switch on", 3, [])]),
            ("Fibre to the home, Kigali", ["To do", "Doing", "Done"], "on_hold", [
                ("Choose the first neighbourhoods", 2, []), ("Permits from the city", 0, ["Kicukiro", "Gasabo"]), ("Pilot with 50 homes", 0, [])]),
        ],
        "Customer experience": [
            ("eSIM for all customers", ["To do", "Doing", "Done"], "at_risk", [
                ("Choose the eSIM platform", 2, []), ("Train shop staff", 1, ["Slides", "Sessions"]), ("Customer guide", 1, []),
                ("Launch in Kigali shops", 0, [])]),
        ],
    },
}
GOALS = {
    "sawa-city": [("Be the favourite supermarket in the North", "currency", "RWF", 0, 60_000_000, 41_000_000),
                  ("Delight our customers", "percent", "%", 72, 90, 84)],
    "imena-telecom": [("Best network in the North", "percent", "%", 61, 85, 74), ("Grow mobile money", "number", "merchants", 3000, 6000, 4100)],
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
    for slug, people in PEOPLE.items():
        oid = org_id(slug)
        name = NAMES[slug]
        rnd = random.Random(f"projects-{slug}")
        with tenant_session(oid) as db:
            business = db.get(Business, oid)
            if business is None:
                business = Business(id=oid, slug=slug, name=name)
                db.add(business)
                db.flush()
            if db.scalar(select(Task.id).limit(1)) is not None:
                results.append((name, 0))
                db.commit()
                continue
            business.emails_enabled = False  # no demo emails to Mailpit
            for role, person in people.items():
                if not db.scalar(select(Person.id).where(Person.email == email(role, slug))):
                    db.add(Person(org_id=oid, email=email(role, slug), name=person, user_id=uuid.uuid5(DEMO_NAMESPACE, email(role, slug))))
            staff = list(people)
            owner = email("owner", slug)
            made = 0
            all_projects = []
            for ti, (team_name, projects) in enumerate(PLANS[slug].items()):
                team = Team(org_id=oid, name=team_name, color=COLORS[(ti * 4 + 8) % len(COLORS)], position=ti)
                db.add(team)
                db.flush()
                for pi, (pname, sections, status, tasks) in enumerate(projects):
                    lead = email(staff[(ti + pi + 1) % len(staff)], slug)
                    start = today - timedelta(days=rnd.randint(20, 45))
                    p = Project(org_id=oid, team_id=team.id, name=pname, color=COLORS[(ti * 5 + pi * 3) % (len(COLORS) - 1)], icon="list",
                                owner_email=lead, start_date=start, due_date=today + timedelta(days=rnd.randint(20, 75)), status=status,
                                is_private=False, is_archived=False, default_view="list", created_by=lead,
                                description=f"<p>{pname}: everything the team does for it, and who does what.</p>",
                                created_at=_at(start, rnd))
                    db.add(p)
                    db.flush()
                    all_projects.append(p)
                    for role in people:
                        db.add(ProjectMember(org_id=oid, project_id=p.id, email=email(role, slug), name=people[role],
                                             role="owner" if email(role, slug) in (lead, owner) else "editor"))
                    secs = []
                    for si, s in enumerate(sections):
                        sec = Section(org_id=oid, project_id=p.id, name=s, position=float(si))
                        db.add(sec)
                        secs.append(sec)
                    db.flush()
                    prev = None
                    for k, (tname, si, subs) in enumerate(tasks):
                        done_section = si == len(sections) - 1 and len(sections) > 2
                        who = email(rnd.choice(staff), slug)
                        due = today + timedelta(days=rnd.choice([-6, -3, -1, 0, 1, 2, 4, 7, 10, 14, 21])) if rnd.random() < .85 else None
                        if done_section and due:
                            due = min(due, today - timedelta(days=1))
                        startd = due - timedelta(days=rnd.randint(2, 9)) if due and rnd.random() < .7 else None
                        created = _at(start + timedelta(days=k), rnd)
                        t = Task(org_id=oid, project_id=p.id, section_id=secs[si].id, name=tname, assignee_email=who, assigned_at=created,
                                 start_date=startd, due_date=due, priority=rnd.choice([None, None, "low", "medium", "high"]),
                                 completed=done_section, completed_at=_at(due or today, rnd) if done_section else None,
                                 completed_by=people[who.split("@")[0]] if done_section else None, is_milestone=tname.startswith(("Opening day", "Switch on", "Launch")),
                                 position=float(k), my_bucket=rnd.choice(["recent", "today", "upcoming", "later"]), my_position=float(k),
                                 likes=[email(rnd.choice(staff), slug)] if rnd.random() < .3 else [], followers=list({lead, who}),
                                 tags=[], created_by=lead, created_by_name=people[lead.split("@")[0]], created_at=created)
                        db.add(t)
                        db.flush()
                        made += 1
                        db.add(Story(org_id=oid, task_id=t.id, kind="activity", text="created this task", by_email=lead,
                                     by_name=people[lead.split("@")[0]], likes=[], created_at=created))
                        if rnd.random() < .45:
                            c = email(rnd.choice(staff), slug)
                            db.add(Story(org_id=oid, task_id=t.id, kind="comment", by_email=c, by_name=people[c.split("@")[0]], likes=[],
                                         text=rnd.choice(["<p>Started on this today.</p>", "<p>Done my part, can you check?</p>",
                                                          "<p>Waiting for the supplier's quote.</p>", "<p>Looks good to me 👍</p>"]),
                                         created_at=created + timedelta(days=1)))
                        for j, sname in enumerate(subs):
                            sd = done_section or rnd.random() < .4
                            db.add(Task(org_id=oid, project_id=p.id, parent_id=t.id, name=sname, assignee_email=email(rnd.choice(staff), slug),
                                        completed=sd, completed_at=_at(today - timedelta(days=2), rnd) if sd else None, is_milestone=False,
                                        position=float(j), my_bucket="upcoming", my_position=float(j), likes=[], followers=[who], tags=[],
                                        created_by=lead, created_by_name=people[lead.split("@")[0]], created_at=created,
                                        due_date=due - timedelta(days=1) if due else None))
                        if prev is not None and rnd.random() < .5 and not done_section:
                            db.add(TaskDependency(org_id=oid, task_id=t.id, blocked_by_id=prev.id))
                        prev = t
                    for w, st in enumerate([status] if status != "on_track" else ["on_track", "on_track"]):
                        db.add(StatusUpdate(org_id=oid, project_id=p.id, status=st, by_email=lead, by_name=people[lead.split("@")[0]],
                                            title={"on_track": "On track for the dates we agreed", "at_risk": "Supplier late: we may slip a week",
                                                   "off_track": "Behind: the van is not financed yet", "on_hold": "Paused until the permits come"}[st],
                                            body="<p>Done this week: the main tasks moved forward. Next: finish the open items before Friday.</p>",
                                            created_at=_at(today - timedelta(days=7 * (1 - w) + 1), rnd)))
            pf = Portfolio(org_id=oid, name="This year's priorities", color=COLORS[10], owner_email=owner, position=0)
            db.add(pf)
            db.flush()
            for i, p in enumerate(all_projects):
                db.add(PortfolioProject(org_id=oid, portfolio_id=pf.id, project_id=p.id, position=i))
            parent = None
            for i, (title, metric, unit, start_v, target, now_v) in enumerate(GOALS[slug]):
                g = Goal(org_id=oid, title=title, owner_email=owner, period=f"{today.year} H2", due_date=date(today.year, 12, 31),
                         metric=metric, unit=unit, start_value=start_v, target_value=target, current_value=now_v,
                         created_at=_at(today - timedelta(days=60), rnd))
                db.add(g)
                db.flush()
                for w in range(6):
                    v = start_v + (now_v - start_v) * (w + 1) / 6
                    db.add(GoalUpdate(org_id=oid, goal_id=g.id, value=round(v, 1), note="Monthly update" if w % 2 == 0 else None,
                                      by_name=people["owner"], created_at=_at(today - timedelta(days=50 - w * 9), rnd)))
                parent = parent or g
            sub = Goal(org_id=oid, parent_id=parent.id, team_id=db.scalar(select(Team.id).order_by(Team.position).limit(1)),
                       title="Deliver this year's projects", owner_email=email(staff[1], slug), period=f"{today.year} H2",
                       due_date=date(today.year, 12, 31), metric="projects", start_value=0, target_value=100, current_value=0,
                       created_at=_at(today - timedelta(days=60), rnd))
            db.add(sub)
            db.flush()
            for p in all_projects[:3]:
                db.add(GoalProject(org_id=oid, goal_id=sub.id, project_id=p.id))
            db.commit()
            results.append((name, made))
    return results
