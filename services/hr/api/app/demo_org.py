"""Two larger demo organisations with a realistic structure, to try Nezal HR at the size of a national digital
services company and of a mobile network operator. The companies and every person in them are made up; the
structure (departments under departments, heads, positions, salaries in RWF) is typical of such organisations.

Kept in step with services/identity/app/demo.py (same slugs, and the same names for the people who sign in).
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import select

from .models import Contract, Department, Employee, LeaveRequest, LeaveType, PayGroup, Position
from .routes.api import today as hr_today

# Department: code, name, parent code, cost centre, location, staff.
# Staff: (job title, monthly gross RWF, how many, sign-in role key or None, reports to (a title in the same
# department; empty: the department's head, the first row)).
ORGS = {
    "ikaze-digital": {
        "signins": {"owner": "Jean Claude Mugabo", "hr-manager": "Diane Uwase", "sysadmin": "Eric Niyonsenga",
                    "employee": "Josiane Mukamana"},
        "departments": [
            ("EXE", "Office of the CEO", None, "CC-100", "Kigali – Head office",
             [("Chief Executive Officer", 6_500_000, 1, "owner", ""), ("Executive Assistant", 900_000, 1, None, "")]),
            ("LEG", "Legal & Compliance", "EXE", "CC-110", "Kigali – Head office",
             [("Head of Legal & Compliance", 3_200_000, 1, None, ""), ("Legal Officer", 1_300_000, 1, None, ""),
              ("Compliance Officer", 1_200_000, 1, None, "")]),
            ("FIN", "Finance & Administration", "EXE", "CC-200", "Kigali – Head office",
             [("Chief Finance Officer", 5_000_000, 1, None, ""), ("Finance Manager", 2_600_000, 1, None, ""),
              ("Accountant", 1_100_000, 2, None, "Finance Manager"), ("Procurement Officer", 1_000_000, 1, None, "Finance Manager"),
              ("Administration Officer", 750_000, 1, None, "")]),
            ("HRD", "Human Resources", "EXE", "CC-210", "Kigali – Head office",
             [("Head of Human Resources", 3_500_000, 1, "hr-manager", ""), ("HR Business Partner", 1_500_000, 1, None, ""),
              ("Payroll & Benefits Officer", 1_200_000, 1, None, ""), ("Talent Acquisition Specialist", 1_100_000, 1, None, "")]),
            ("TEC", "Technology", "EXE", "CC-300", "Kigali – Head office",
             [("Chief Technology Officer", 6_000_000, 1, None, "")]),
            ("ENG", "Software Engineering", "TEC", "CC-310", "Kigali – Head office",
             [("Engineering Manager", 3_800_000, 1, None, ""), ("Senior Software Engineer", 2_600_000, 2, None, ""),
              ("Software Engineer", 1_700_000, 4, None, "Senior Software Engineer"), ("QA Engineer", 1_400_000, 2, None, "")]),
            ("INF", "Infrastructure & Security", "TEC", "CC-320", "Kigali – Head office",
             [("Head of Infrastructure", 3_200_000, 1, None, ""), ("DevOps Engineer", 1_900_000, 2, None, ""),
              ("Information Security Officer", 2_000_000, 1, None, ""), ("System Administrator", 1_400_000, 1, "sysadmin", "")]),
            ("DAT", "Data & Analytics", "TEC", "CC-330", "Kigali – Head office",
             [("Data Lead", 2_800_000, 1, None, ""), ("Data Analyst", 1_400_000, 2, None, "")]),
            ("PRD", "Product", "EXE", "CC-400", "Kigali – Head office",
             [("Head of Product", 3_600_000, 1, None, ""), ("Product Manager", 2_200_000, 2, None, ""),
              ("UX/UI Designer", 1_500_000, 1, None, "")]),
            ("OPS", "Operations & Partnerships", "EXE", "CC-500", "Kigali – Head office",
             [("Chief Operating Officer", 5_200_000, 1, None, ""), ("Partnerships Manager", 2_400_000, 1, None, ""),
              ("Agent Network Coordinator", 1_200_000, 1, None, "")]),
            ("FLD", "Field Operations", "OPS", "CC-510", "Musanze – Northern office",
             [("Field Operations Supervisor", 1_300_000, 1, None, ""), ("Field Officer", 650_000, 4, None, "")]),
            ("CXP", "Customer Experience", "EXE", "CC-600", "Kigali – Contact centre",
             [("Head of Customer Experience", 3_000_000, 1, None, ""), ("Contact Centre Supervisor", 1_100_000, 1, None, ""),
              ("Customer Care Agent", 450_000, 6, "employee", "Contact Centre Supervisor"),
              ("Quality Assurance Officer", 800_000, 1, None, "")]),
            ("MKT", "Marketing & Communications", "EXE", "CC-700", "Kigali – Head office",
             [("Head of Marketing & Communications", 3_000_000, 1, None, ""), ("Communications Officer", 1_100_000, 1, None, ""),
              ("Digital Marketing Officer", 1_000_000, 1, None, "")]),
        ],
    },
    "imena-telecom": {
        "signins": {"owner": "Alain Rwigema", "hr-manager": "Clementine Mukeshimana", "sysadmin": "Patrick Habimana",
                    "employee": "Aline Ingabire"},
        "departments": [
            ("EXE", "Office of the CEO", None, "100", "Kigali – Head office",
             [("Chief Executive Officer", 9_000_000, 1, "owner", ""), ("Executive Assistant", 1_100_000, 1, None, ""),
              ("Company Secretary", 3_000_000, 1, None, "")]),
            ("FIN", "Finance", "EXE", "200", "Kigali – Head office",
             [("Chief Financial Officer", 7_000_000, 1, None, ""), ("Financial Controller", 3_800_000, 1, None, ""),
              ("Treasury Manager", 3_200_000, 1, None, ""), ("Accountant", 1_300_000, 3, None, "Financial Controller"),
              ("Revenue Assurance Analyst", 1_600_000, 2, None, "Financial Controller")]),
            ("HRD", "Human Resources", "EXE", "210", "Kigali – Head office",
             [("Chief Human Resources Officer", 5_500_000, 1, "hr-manager", ""), ("HR Business Partner", 2_000_000, 2, None, ""),
              ("Payroll Officer", 1_400_000, 1, None, ""), ("Learning & Development Specialist", 1_500_000, 1, None, "")]),
            ("TEC", "Technology", "EXE", "300", "Kigali – Head office",
             [("Chief Technology Officer", 7_500_000, 1, None, "")]),
            ("RAN", "Radio Network", "TEC", "310", "Kigali – Network centre",
             [("Radio Network Manager", 3_600_000, 1, None, ""), ("RF Engineer", 1_900_000, 3, None, ""),
              ("Field Maintenance Technician", 800_000, 4, None, "RF Engineer")]),
            ("COR", "Core Network", "TEC", "320", "Kigali – Network centre",
             [("Core Network Manager", 3_600_000, 1, None, ""), ("Core Network Engineer", 2_000_000, 3, None, "")]),
            ("ITS", "IT Systems", "TEC", "330", "Kigali – Head office",
             [("IT Manager", 3_200_000, 1, None, ""), ("System Administrator", 1_500_000, 1, "sysadmin", ""),
              ("Network Operations Centre Engineer", 1_300_000, 3, None, ""), ("Billing Systems Analyst", 1_700_000, 1, None, "")]),
            ("MOM", "Mobile Money", "EXE", "400", "Kigali – Head office",
             [("Chief Mobile Money Officer", 6_500_000, 1, None, ""), ("Mobile Money Product Manager", 2_600_000, 1, None, ""),
              ("Agent Network Manager", 2_400_000, 1, None, ""), ("Merchant Payments Officer", 1_300_000, 2, None, "Agent Network Manager"),
              ("Fraud Analyst", 1_600_000, 2, None, ""), ("Mobile Money Support Analyst", 900_000, 3, None, "")]),
            ("SAL", "Sales & Distribution", "EXE", "500", "Kigali – Head office",
             [("Chief Sales Officer", 6_000_000, 1, None, ""), ("Regional Sales Manager – Kigali", 2_800_000, 1, None, ""),
              ("Regional Sales Manager – Provinces", 2_800_000, 1, None, ""),
              ("Sales Executive", 1_000_000, 3, None, "Regional Sales Manager – Kigali"),
              ("Territory Sales Representative", 750_000, 3, None, "Regional Sales Manager – Provinces"),
              ("Trade Marketing Officer", 1_200_000, 1, None, "")]),
            ("CXP", "Customer Experience", "EXE", "600", "Kigali – Service centre",
             [("Head of Customer Experience", 3_800_000, 1, None, ""), ("Service Centre Manager", 1_800_000, 1, None, ""),
              ("Customer Service Agent", 550_000, 5, "employee", "Service Centre Manager"),
              ("Complaints Resolution Officer", 900_000, 1, None, "")]),
            ("MKT", "Marketing", "EXE", "700", "Kigali – Head office",
             [("Chief Marketing Officer", 6_000_000, 1, None, ""), ("Brand Manager", 2_400_000, 1, None, ""),
              ("Digital Marketing Specialist", 1_500_000, 2, None, ""), ("Sponsorship & Events Officer", 1_200_000, 1, None, "")]),
            ("LEG", "Legal & Regulatory Affairs", "EXE", "800", "Kigali – Head office",
             [("Head of Legal & Regulatory Affairs", 4_500_000, 1, None, ""), ("Regulatory Affairs Officer", 1_800_000, 1, None, ""),
              ("Legal Counsel", 2_200_000, 1, None, "")]),
            ("RSK", "Risk & Internal Audit", "EXE", "810", "Kigali – Head office",
             [("Chief Risk Officer", 5_000_000, 1, None, ""), ("Internal Auditor", 1_800_000, 2, None, ""),
              ("Information Security Officer", 2_200_000, 1, None, "")]),
        ],
    },
}

FIRST = {"female": ["Aline", "Grace", "Divine", "Sandrine", "Claudine", "Vestine", "Josiane", "Solange", "Yvonne", "Chantal",
                    "Esperance", "Nadine", "Alice", "Christine", "Jeanne", "Liliane", "Gisele", "Ange", "Delphine", "Olive"],
         "male": ["Eric", "Patrick", "Olivier", "Emmanuel", "Fabrice", "Kevin", "Samuel", "David", "Innocent", "Jean Paul",
                  "Aimable", "Didier", "Thierry", "Gilbert", "Yves", "Moses", "Felix", "Christian", "Theoneste", "Pacifique"]}
LAST = ["Mugisha", "Uwimana", "Habimana", "Niyonzima", "Mukamana", "Nshimiyimana", "Uwase", "Ndayisaba", "Iradukunda",
        "Ishimwe", "Hakizimana", "Nkurunziza", "Umutoni", "Bizimana", "Mutesi", "Munyaneza", "Tuyishime", "Nsengimana",
        "Kayitesi", "Byiringiro", "Gatete", "Rukundo", "Murekatete", "Ntwari", "Kamanzi", "Ingabire", "Twagirayezu", "Uwera"]
BANKS = ["Bank of Kigali", "I&M Bank", "Equity Bank", "BPR Bank", "Access Bank", "Ecobank"]


def _people(spec: dict):
    """Everyone in order, with a made-up but stable name, gender and birth date."""
    rows, n = [], 0
    used = set(spec["signins"].values())
    for code, _, _, _, _, staff in spec["departments"]:
        for title, salary, count, role, boss in staff:
            for i in range(count):
                n += 1
                if role and i == 0:
                    full = spec["signins"][role]
                    gender = "female" if full.split()[0] in FIRST["female"] or full.split()[0] in ("Diane", "Clementine") else "male"
                else:
                    gender = "female" if n % 2 else "male"
                    k = n
                    while True:
                        full = f"{FIRST[gender][k % 20]} {LAST[(k * 11 + 3) % len(LAST)]}"  # 11 and 28 share no factor: 140 names each
                        if full not in used:
                            break
                        k += 1
                    used.add(full)
                rows.append({"n": n, "dept": code, "title": title, "salary": salary, "role": role if i == 0 else None,
                             "boss": boss, "full": full, "gender": gender, "first_of_title": i == 0})
    return rows


def seed_org(db, org: uuid.UUID, slug: str, group: PayGroup, email_domain: str) -> int:
    spec = ORGS[slug]
    depts: dict[str, Department] = {}
    for code, name, parent, centre, place, _ in spec["departments"]:
        d = Department(org_id=org, name=name, code=code, cost_centre=centre, location=place, is_active=True,
                       parent_id=depts[parent].id if parent else None)
        db.add(d)
        db.flush()
        depts[code] = d
    positions: dict[tuple[str, str], Position] = {}
    made: list[tuple[dict, Employee]] = []
    for p in _people(spec):
        key = (p["dept"], p["title"])
        if key not in positions:
            positions[key] = Position(org_id=org, pay_group_id=group.id, department_id=depts[p["dept"]].id, name=p["title"],
                                      base_salary=p["salary"], is_active=True)
            db.add(positions[key])
            db.flush()
        n = p["n"]
        first, last = p["full"].rsplit(" ", 1)
        hired = date(2019 + n % 7, 1 + (n * 5) % 12, 1 + n % 27)
        born = date(1975 + (n * 3) % 25, 1 + n % 12, 1 + (n * 11) % 28)
        e = Employee(org_id=org, number=n, first_name=first, last_name=last, gender=p["gender"], date_of_birth=born,
                     national_id=f"1{born.year}{8 if p['gender'] == 'male' else 7}{n:07d}{n % 10}{n % 97:02d}",
                     phone=f"078{(n * 7919) % 10_000_000:07d}",
                     email=f"{p['role']}@{slug}.{email_domain}" if p["role"] else None,
                     job_title=p["title"], department_id=depts[p["dept"]].id, hire_date=hired, status="active",
                     bank_name=BANKS[n % len(BANKS)] if n % 4 else None,
                     bank_account=f"{4000 + n:04d}{(n * 104729) % 100_000_000:08d}" if n % 4 else None,
                     momo_number=None if n % 4 else f"0788{n:06d}")
        db.add(e)
        db.flush()
        db.add(Contract(org_id=org, employee_id=e.id, kind="permanent", job_title=p["title"], start_date=hired,
                        position_id=positions[key].id, gross_salary=p["salary"], hours_per_week=40, user_name="Nezal demo"))
        made.append((p, e))
    # Heads and reporting lines, once everyone exists.
    first_of = {}
    for p, e in made:
        first_of.setdefault((p["dept"], p["title"]), e)
    for code, _, parent, _, _, staff in spec["departments"]:
        head = first_of[(code, staff[0][0])]
        depts[code].head_id = head.id
    for p, e in made:
        code = p["dept"]
        head = depts[code].head_id
        if e.id == head:
            parent = next(d for d in spec["departments"] if d[0] == code)[2]
            e.manager_id = depts[parent].head_id if parent else None
        else:
            boss = first_of.get((code, p["boss"])) if p["boss"] else None
            e.manager_id = boss.id if boss is not None and boss.id != e.id else head
    db.flush()
    _leave(db, org, [e for _, e in made])
    return len(made)


def _leave(db, org, people: list[Employee]) -> None:
    """A little leave history, and two requests waiting for a decision (they show under managers' bells)."""
    annual = db.scalar(select(LeaveType).where(LeaveType.org_id == org, LeaveType.is_annual.is_(True)))
    if annual is None:
        return
    today = hr_today()  # the company's day (Kigali), not the server's
    for i, e in enumerate(people[3::7][:6]):
        start = today - timedelta(days=30 + i * 9)
        while start.weekday() > 4:
            start += timedelta(days=1)
        end = start + timedelta(days=3)
        db.add(LeaveRequest(org_id=org, employee_id=e.id, leave_type_id=annual.id, start_date=start, end_date=end, days=4,
                            reason="Family visit", status="approved", requested_by_name=e.full_name,
                            decided_by_name="Demo manager"))
    for i, e in enumerate(people[5::11][:2]):
        start = today + timedelta(days=14 + i * 7)
        while start.weekday() > 4:
            start += timedelta(days=1)
        db.add(LeaveRequest(org_id=org, employee_id=e.id, leave_type_id=annual.id, start_date=start, end_date=start + timedelta(days=1),
                            days=2, reason="Personal matters", status="pending", requested_by_name=e.full_name))
