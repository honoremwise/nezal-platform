"""Demo staff for the demo companies made by the account service's seeder (local machine only).

    docker compose exec identity python -m app.cli seed-demo   # first: companies and sign-ins
    docker compose exec hr-api python -m app.cli seed-demo     # then: employees, contracts, departments

Company ids and emails match services/identity/app/demo.py, so the people who sign in find their
own employee record. Keep the two in step.
"""

import uuid
from datetime import date

from sqlalchemy import func, select

from .db import tenant_session
from .models import Contract, Department, Employee, PayGroup
from .routes.signin import ensure_business

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")
EMAIL_DOMAIN = "demo.rw"

# role key, job title, department, monthly gross salary (RWF), reports to (role key)
JOBS = {
    "owner": ("Managing director", "Management", 1_500_000, None),
    "sysadmin": ("System administrator", "Management", 650_000, "owner"),
    "hr-manager": ("HR manager", "Management", 800_000, "owner"),
    "shop-manager": ("Shop manager", "Operations", 600_000, "owner"),
    "cashier": ("Cashier", "Operations", 250_000, "shop-manager"),
    "employee": ("Officer", "Operations", 350_000, "hr-manager"),
}

# slug, name, people with a Nezal sign-in (role key, full name), more staff without one (name, job, salary)
DEMO = [
    ("umuco-consulting", "Umuco Consulting",
     [("owner", "Patrick Nkurunziza"), ("hr-manager", "Grace Uwimana"), ("employee", "Olivier Niyonzima"),
      ("sysadmin", "Claude Iradukunda")],
     [("Aimable Mutabazi", "Consultant", 550_000), ("Clarisse Uwamahoro", "Accountant", 480_000)]),
    ("inzozi-restaurant", "Inzozi Restaurant",
     [("owner", "Josiane Ingabire"), ("shop-manager", "Fabrice Ndayisaba"), ("cashier", "Sandrine Umutoni"),
      ("hr-manager", "Yvonne Mukeshimana"), ("employee", "Emmanuel Hakizimana"), ("sysadmin", "Kevin Shema")],
     [("Jean Paul Nsengimana", "Chef", 420_000), ("Aline Mukamurenzi", "Waiter", 150_000),
      ("Eric Habiyaremye", "Waiter", 150_000)]),
    ("simba-market", "Simba Market",
     [("owner", "Theogene Bizimana"), ("shop-manager", "Christine Uwera"), ("cashier", "David Manzi"),
      ("hr-manager", "Solange Nyiraneza"), ("employee", "Innocent Twagirimana"), ("sysadmin", "Alice Umuhoza")],
     [("Bosco Ntawukuriryayo", "Storekeeper", 280_000), ("Vestine Uwizeyimana", "Cashier", 250_000)]),
    ("sawa-city", "Sawa City",
     [("owner", "Celestin Kayitare"), ("shop-manager", "Jeannette Uwamahoro"), ("cashier", "Fabrice Iradukunda"),
      ("hr-manager", "Esperance Mukandoli"), ("employee", "Gilbert Nsabimana"), ("sysadmin", "Yves Munyaneza")],
     [("Nadine Mutoni", "Cashier", 250_000), ("Thierry Habineza", "Cashier", 250_000), ("Jean Damascene Hakizimana", "Butcher", 300_000),
      ("Liliane Uwera", "Baker", 280_000), ("Moses Nkundabanyanga", "Storekeeper", 280_000), ("Ange Iradukunda", "Delivery rider", 200_000)]),
]


# Larger made-up organisations with departments under departments, heads and positions (see demo_org.py).
BIG = [("ikaze-digital", "Ikaze Digital Services"), ("imena-telecom", "Imena Telecom")]


# On Simba Market's US payroll (cents): name, job, pay basis, monthly salary or hourly rate, exempt from overtime, W-4 status
US_STAFF = [("Michael Johnson", "Purchasing manager", "salary", 650_000, True, "married"),
            ("Sarah Davis", "Sales associate", "hourly", 2_250, False, "single")]


def org_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, slug)


def seed() -> list[tuple[str, int]]:
    """Add the staff of each demo company that has none yet, and anything newer demos add. Returns (company, people added)."""
    done = []
    for slug, name, people, others in DEMO:
        org = org_id(slug)
        ensure_business(org, slug, name)
        with tenant_session(org) as db:
            if db.scalar(select(func.count()).select_from(Employee).where(Employee.org_id == org)):
                # Already seeded: only what later versions of the demo added (the US payroll).
                added = _add_us_payroll(db, org) if slug == "simba-market" else 0
                db.commit()
                done.append((name, added))
                continue
            departments = {}
            for dept in ("Management", "Operations"):
                departments[dept] = Department(org_id=org, name=dept, is_active=True)
                db.add(departments[dept])
            db.flush()
            made: dict[str, Employee] = {}
            bosses: list[tuple[Employee, str | None]] = []
            rows = [(key, full, *JOBS[key], f"{key}@{slug}.{EMAIL_DOMAIN}") for key, full in people]
            rows += [(None, full, job, "Operations", salary, "shop-manager" if "shop-manager" in dict(people) else "owner", None)
                     for full, job, salary in others]
            for number, (key, full, job, dept, salary, boss, email) in enumerate(rows, start=1):
                first, last = full.rsplit(" ", 1)
                hired = date(2024 + number % 2, 1 + number % 12, 1)
                e = Employee(org_id=org, number=number, first_name=first, last_name=last, email=email, job_title=job,
                             department_id=departments[dept].id, hire_date=hired, status="active",
                             momo_number=f"0788{number:06d}")
                db.add(e)
                db.flush()
                db.add(Contract(org_id=org, employee_id=e.id, kind="permanent", job_title=job, start_date=hired,
                                gross_salary=salary, hours_per_week=45, user_name="Nezal demo"))
                if key:
                    made[key] = e
                bosses.append((e, boss))
            if slug == "simba-market":  # a few people on a US payroll, to try a second country
                rows += [None] * _add_us_payroll(db, org)
            for e, boss_key in bosses:  # once everyone exists
                boss = made.get(boss_key or "")
                if boss is not None and boss.id != e.id:
                    e.manager_id = boss.id
            db.commit()
            done.append((name, len(rows)))
    from .demo_org import seed_org

    for slug, name in BIG:
        org = org_id(slug)
        ensure_business(org, slug, name)
        with tenant_session(org) as db:
            if db.scalar(select(func.count()).select_from(Employee).where(Employee.org_id == org)):
                done.append((name, 0))
                continue
            group = db.scalar(select(PayGroup).where(PayGroup.org_id == org).order_by(PayGroup.created_at))
            added = seed_org(db, org, slug, group, EMAIL_DOMAIN)
            db.commit()
            done.append((name, added))
    return done


def _add_us_payroll(db, org) -> int:
    """Simba Market's "USA payroll" group and its staff, whatever of them is missing. Returns people added."""
    us = db.scalar(select(PayGroup).where(PayGroup.org_id == org, PayGroup.name == "USA payroll"))
    if us is None:
        us = PayGroup(org_id=org, name="USA payroll", country="US", currency="USD", frequency="biweekly",
                      anchor=date(2026, 1, 5), weekly_hours=40, overtime_multiplier="1.5", is_active=True)
        db.add(us)
        db.flush()
    operations = db.scalar(select(Department).where(Department.org_id == org, Department.name == "Operations"))
    added = 0
    for full, job, basis, amount, exempt, status in US_STAFF:
        first, last = full.rsplit(" ", 1)
        if db.scalar(select(Employee.id).where(Employee.org_id == org, Employee.first_name == first,
                                               Employee.last_name == last)) is not None:
            continue
        number = (db.scalar(select(func.max(Employee.number)).where(Employee.org_id == org)) or 0) + 1
        e = Employee(org_id=org, number=number, first_name=first, last_name=last, job_title=job,
                     department_id=operations.id if operations else None, hire_date=date(2025, 6, 2), status="active",
                     pay_group_id=us.id, overtime_eligible=not exempt, w4_filing_status=status,
                     bank_name="Chase", bank_account=f"00{number:08d}")
        db.add(e)
        db.flush()
        db.add(Contract(org_id=org, employee_id=e.id, kind="permanent", job_title=job, start_date=e.hire_date,
                        pay_basis=basis, gross_salary=amount if basis == "salary" else 0,
                        hourly_rate=amount if basis == "hourly" else None, hours_per_week=40, user_name="Nezal demo"))
        added += 1
    return added
