"""A made-up private university for trying Nezal Campus on a local machine.

Kigali University of Technology: two schools, four departments, four programmes with their curricula, the current
academic year in two semesters, an example grading scale (made up: each university types in its own) and some
students. Running it again leaves a university that already has students as it is.
"""

import random
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select

from .db import tenant_session
from . import fees, results
from .models import (AcademicYear, Adjustment, Application, Business, CurriculumItem, Department, FeeStructure, GradingScale,
                     Intake, IntakeProgramme, Mark, MarkSheet, Module, Payment, Period, Programme, Registration, School,
                     Room, StaffRole, Student, Teaching, ClassSlot)

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")  # the same as the account site's demo
SLUG, NAME = "kigali-university", "Kigali University of Technology"
EMAIL_DOMAIN = "demo.rw"
DEMO_STUDENT = "student@kigali-university.demo.rw"

SCHOOLS = [("SCI", "School of Computing and Engineering", [("CS", "Computer Science"), ("CE", "Civil Engineering")]),
           ("SBE", "School of Business and Economics", [("ACC", "Accounting and Finance"), ("MGT", "Management")])]

# code, name, department, level, years, credits; modules: (code, title, credits, year, semester, kind)
PROGRAMMES = [
    ("BIT", "Bachelor of Science in Information Technology", "CS", "bachelor", 4, 480, [
        ("CS101", "Introduction to Programming", 15, 1, 1, "core"), ("CS102", "Computer Systems", 15, 1, 1, "core"),
        ("MA101", "Discrete Mathematics", 10, 1, 1, "core"), ("CS111", "Object-Oriented Programming", 15, 1, 2, "core"),
        ("CS112", "Databases", 15, 1, 2, "core"), ("CS113", "Web Design", 10, 1, 2, "elective"),
        ("CS201", "Data Structures and Algorithms", 15, 2, 1, "core"), ("CS202", "Computer Networks", 15, 2, 1, "core"),
        ("CS211", "Software Engineering", 15, 2, 2, "core"), ("CS212", "Mobile Applications", 10, 2, 2, "elective")]),
    ("BCE", "Bachelor of Science in Civil Engineering", "CE", "bachelor", 4, 480, [
        ("MA101", "Discrete Mathematics", 10, 1, 1, "core"), ("CE101", "Engineering Drawing", 15, 1, 1, "core"),
        ("CE102", "Engineering Mechanics", 15, 1, 2, "core"), ("CE201", "Surveying", 15, 2, 1, "core")]),
    ("BACC", "Bachelor of Accounting", "ACC", "bachelor", 3, 360, [
        ("AC101", "Principles of Accounting", 15, 1, 1, "core"), ("EC101", "Microeconomics", 10, 1, 1, "core"),
        ("AC102", "Business Law", 10, 1, 2, "core"), ("AC201", "Financial Reporting", 15, 2, 1, "core")]),
    ("DBM", "Diploma in Business Management", "MGT", "diploma", 2, 240, [
        ("MG101", "Introduction to Management", 15, 1, 1, "core"), ("EC101", "Microeconomics", 10, 1, 1, "core"),
        ("MG102", "Marketing", 15, 1, 2, "core")]),
]

MODULE_DEPARTMENT = {"MA": "CS", "EC": "ACC"}  # shared modules taught by one department

EXAMPLE_BANDS = [{"min": 80, "grade": "A", "points": 5, "pass": True}, {"min": 70, "grade": "B", "points": 4, "pass": True},
                 {"min": 60, "grade": "C", "points": 3, "pass": True}, {"min": 50, "grade": "D", "points": 2, "pass": True},
                 {"min": 0, "grade": "F", "points": 0, "pass": False}]
EXAMPLE_CLASSES = [{"min": 4.5, "name": "First class"}, {"min": 3.5, "name": "Second class, upper"},
                   {"min": 2.5, "name": "Second class, lower"}, {"min": 2.0, "name": "Pass"}]

FIRST = [("Aline", "female"), ("Eric", "male"), ("Diane", "female"), ("Jean Paul", "male"), ("Claudine", "female"),
         ("Patrick", "male"), ("Josiane", "female"), ("Olivier", "male"), ("Sandrine", "female"), ("Kevin", "male"),
         ("Divine", "female"), ("Fabrice", "male"), ("Grace", "female"), ("Samuel", "male"), ("Ange", "female"),
         ("Moise", "male"), ("Esther", "female"), ("Yves", "male"), ("Clarisse", "female"), ("Thierry", "male")]
LAST = ["Uwase", "Mugisha", "Iradukunda", "Niyonsenga", "Mukamana", "Habimana", "Ishimwe", "Nshuti", "Umutoni", "Manzi",
        "Ingabire", "Hakizimana", "Uwimana", "Ndayisaba", "Kayitesi", "Bizimana", "Mutesi", "Shema", "Ineza", "Gatete"]


def org_id(slug: str = SLUG) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, slug)


def current_year(today: date) -> tuple[str, date, date, list[tuple[str, date, date]]]:
    start = today.year if today.month >= 9 else today.year - 1
    return (f"{start}/{start + 1}", date(start, 9, 1), date(start + 1, 7, 31),
            [("Semester 1", date(start, 9, 8), date(start + 1, 1, 23)), ("Semester 2", date(start + 1, 2, 2), date(start + 1, 6, 26))])


def seed(today: date | None = None) -> list[tuple[str, int]]:
    today = today or date.today()
    oid = org_id()
    rnd = random.Random(SLUG)
    with tenant_session(oid) as db:
        business = db.get(Business, oid)
        if business is None:
            business = Business(id=oid, slug=SLUG, name=NAME)
            db.add(business)
            db.flush()
        seed_offices(db, business)
        if db.scalar(select(Student.id).limit(1)) is not None:
            seed_admissions(db, business, today)
            seed_fees(db, business, today)
            db.flush()
            seed_marks(db, business)
            seed_timetable(db, business)
            db.commit()
            return [(NAME, 0)]
        scale = GradingScale(org_id=oid, name="Example scale (made up: replace it with yours)", bands=EXAMPLE_BANDS,
                             classify_by="gpa", classes=EXAMPLE_CLASSES, is_default=True)
        db.add(scale)
        departments = {}
        for code, name, depts in SCHOOLS:
            school = School(org_id=oid, code=code, name=name)
            if code == "SCI":  # the account site's demo dean and head of department
                school.dean_email, school.dean_name = f"dean@{SLUG}.{EMAIL_DOMAIN}", "Emmanuel Gasana"
            db.add(school)
            for dcode, dname in depts:
                departments[dcode] = Department(org_id=oid, school=school, code=dcode, name=dname)
                if dcode == "CS":
                    departments[dcode].head_email, departments[dcode].head_name = f"head@{SLUG}.{EMAIL_DOMAIN}", "Jeanne Mukamana"
                db.add(departments[dcode])
        db.flush()
        modules: dict[str, Module] = {}
        programmes = []
        for code, name, dept, level, years, credits, lines in PROGRAMMES:
            p = Programme(org_id=oid, code=code, name=name, department_id=departments[dept].id, level=level,
                          duration_years=years, credits_required=credits, grading_scale_id=scale.id)
            db.add(p)
            db.flush()
            for mcode, title, mcredits, year, semester, kind in lines:
                if mcode not in modules:
                    owner = MODULE_DEPARTMENT.get(mcode[:2], dept)
                    modules[mcode] = Module(org_id=oid, code=mcode, title=title, credits=mcredits,
                                            department_id=departments[owner].id,
                                            assessment=[{"name": "Coursework", "weight": 40}, {"name": "Final exam", "weight": 60}])
                    db.add(modules[mcode])
                    db.flush()
                db.add(CurriculumItem(org_id=oid, programme_id=p.id, module_id=modules[mcode].id, study_year=year,
                                      period_position=semester, kind=kind))
            programmes.append(p)
        name, starts, ends, periods = current_year(today)
        year = AcademicYear(org_id=oid, name=name, starts_on=starts, ends_on=ends, is_current=True)
        year.periods = [Period(org_id=oid, position=i + 1, name=n, starts_on=s, ends_on=e) for i, (n, s, e) in enumerate(periods)]
        db.add(year)
        count = 0
        for p, howmany in zip(programmes, (24, 10, 14, 8)):
            for _ in range(howmany):
                first, gender = rnd.choice(FIRST)
                last = rnd.choice(LAST)
                study_year = rnd.randint(1, min(2, p.duration_years))
                intake_year = starts.year - study_year + 1
                business.student_seq += 1
                db.add(Student(
                    org_id=oid, reg_number=f"{intake_year}/{business.student_seq:05d}", first_name=first, last_name=last,
                    gender=gender, date_of_birth=date(intake_year - rnd.randint(18, 23), rnd.randint(1, 12), rnd.randint(1, 28)),
                    nationality="Rwandan", email=f"{first.split()[0].lower()}.{last.lower()}{business.student_seq}@students.{EMAIL_DOMAIN}",
                    phone=f"+250 78{rnd.randint(0, 9)} {rnd.randint(100, 999)} {rnd.randint(100, 999)}", programme_id=p.id,
                    study_year=study_year, intake=f"September {intake_year}", admitted_on=date(intake_year, 9, 1),
                    sponsor=rnd.choice(("self", "self", "self", "government", "scholarship")), status="active",
                    user_name="Demo"))
                count += 1
        db.flush()
        # The account site's demo student (student@kigali-university.demo.rw) is the first BIT student.
        first = db.scalar(select(Student).where(Student.programme_id == programmes[0].id).order_by(Student.reg_number))
        first.first_name, first.last_name, first.gender = "Belyse", "Ingabire", "female"
        first.email, first.account_status = DEMO_STUDENT, "active"
        seed_admissions(db, business, today)
        seed_fees(db, business, today)
        db.flush()
        seed_marks(db, business)
        seed_timetable(db, business)
        db.commit()
    return [(NAME, count)]


# An open intake, with applications at every step (no documents: the made-up applicants sent none).
APPLICANTS = [("Belyse", "Uwera", "female", "BIT", "submitted"), ("Jean de Dieu", "Kamanzi", "male", "BIT", "submitted"),
              ("Nadine", "Umuhoza", "female", "BACC", "submitted"), ("Emmanuel", "Niyitegeka", "male", "BIT", "review"),
              ("Solange", "Mukeshimana", "female", "DBM", "review"), ("Pacifique", "Ntwari", "male", "BCE", "admitted"),
              ("Alice", "Uwamahoro", "female", "BIT", "admitted"), ("Gilbert", "Mutabazi", "male", "BACC", "accepted"),
              ("Chantal", "Nyiransabimana", "female", "BIT", "waitlisted"), ("Innocent", "Habyarimana", "male", "DBM", "rejected")]


def seed_admissions(db, business: Business, today: date) -> None:
    if db.scalar(select(Intake.id).limit(1)) is not None:
        return
    programmes = {p.code: p for p in db.scalars(select(Programme))}
    start = date(today.year + (1 if today.month >= 9 else 0), 9, 1)
    intake = Intake(org_id=business.id, name=f"September {start.year}", opens_on=today - timedelta(days=20),
                    closes_on=today + timedelta(days=70), classes_start_on=start + timedelta(days=7), is_published=True,
                    instructions="Applicants need a secondary school leaving certificate (or their results) and an identity document.",
                    letter_note="Please report to the registrar's office in the week before classes start, with the originals of your documents.",
                    requirements=[{"key": "results", "name": "Secondary school certificate or results", "required": True},
                                  {"key": "identity", "name": "National ID or passport", "required": True},
                                  {"key": "photo", "name": "Passport photo", "required": False}])
    intake.programmes = [IntakeProgramme(org_id=business.id, programme_id=programmes[code].id, places=places)
                         for code, places in (("BIT", 60), ("BCE", 30), ("BACC", 40), ("DBM", None))]
    db.add(intake)
    db.flush()
    decided = datetime.now(timezone.utc) - timedelta(days=3)
    for first, last, gender, code, status in APPLICANTS:
        business.application_seq += 1
        p = programmes[code]
        admitted = status in ("admitted", "accepted")
        db.add(Application(
            org_id=business.id, intake_id=intake.id, number=f"APP-{intake.opens_on.year}-{business.application_seq:05d}",
            token=secrets.token_urlsafe(32), first_name=first, last_name=last, gender=gender,
            date_of_birth=date(today.year - 19, 3, 14), nationality="Rwandan",
            email=f"{first.split()[0].lower()}.{last.lower()}@applicants.{EMAIL_DOMAIN}", phone="+250 788 000 000",
            previous_school="Groupe Scolaire (made up)", qualification=f"Advanced level certificate, {today.year}",
            sponsor="self", locale="en", first_choice_id=p.id, status=status,
            admitted_programme_id=p.id if admitted else None,
            decided_by="Olivier Habimana" if status in ("admitted", "accepted", "waitlisted", "rejected") else None,
            decided_at=decided if status in ("admitted", "accepted", "waitlisted", "rejected") else None,
            responded_at=decided + timedelta(days=1) if status == "accepted" else None))


# Made-up fees (each university enters its own): billed to every student, paid in part, some payments waiting.
FEE_LINES = [("Tuition, semester 1", "600000", 0), ("Tuition, semester 2", "600000", 5), ("Registration fee", "50000", 0),
             ("Student services", "30000", 0)]


def seed_fees(db, business: Business, today: date) -> None:
    if db.scalar(select(FeeStructure.id).limit(1)) is not None:
        return
    year = db.scalar(select(AcademicYear).where(AcademicYear.is_current.is_(True)))
    if year is None:
        return
    rnd = random.Random(f"{SLUG}-fees")
    structure = FeeStructure(org_id=business.id, year_id=year.id, name=f"Fees {year.name} (example, made up)",
                             lines=[{"name": n, "amount": a, "due_on": (year.starts_on + timedelta(days=14 + 30 * m)).isoformat()}
                                    for n, a, m in FEE_LINES])
    structure.year = year
    db.add(structure)
    db.flush()
    fees.bill(db, structure, business, "Demo")
    db.flush()
    total = sum(fees.money(a) for _, a, _ in FEE_LINES)
    first = db.scalar(select(Period).where(Period.year_id == year.id, Period.position == 1))
    paid_on = min(today, year.starts_on + timedelta(days=20))
    for student in db.scalars(select(Student).where(Student.status == "active").order_by(Student.reg_number)):
        if student.sponsor == "scholarship":
            db.add(Adjustment(org_id=business.id, student_id=student.id, year_id=year.id, kind="scholarship",
                              amount=total / 2, reason="Merit scholarship (example)", user_name="Demo"))
        share = rnd.choice((0, 0.25, 0.5, 0.5, 1, 1, 1))
        if share:
            p = Payment(org_id=business.id, student_id=student.id, year_id=year.id,
                        amount=(total * fees.Decimal(str(share))).quantize(fees.CENT), method=rnd.choice(("bank_slip", "mobile_money")),
                        reference=f"DEMO{rnd.randint(10**7, 10**8 - 1)}", paid_on=paid_on, status="confirmed", source="manual",
                        recorded_by="Demo", confirmed_by="Demo")
            p.receipt_number = fees.next_receipt(business, paid_on.year)
            db.add(p)
        elif rnd.random() < 0.4:
            db.add(Payment(org_id=business.id, student_id=student.id, year_id=year.id, amount=fees.Decimal("300000.00"),
                           method="mobile_money", reference=f"MP{rnd.randint(10**9, 10**10 - 1)}", paid_on=paid_on,
                           status="pending", source="manual", recorded_by="Demo"))
    db.flush()
    if first is None:
        return
    for student in db.scalars(select(Student).where(Student.status == "active")):
        if not fees.is_cleared(fees.account(db, student.id, year.id), business.clearance_percent):
            continue
        core = [str(c.module_id) for c in db.scalars(select(CurriculumItem).where(
            CurriculumItem.programme_id == student.programme_id, CurriculumItem.study_year == student.study_year,
            CurriculumItem.period_position == 1, CurriculumItem.kind == "core"))]
        if core:
            db.add(Registration(org_id=business.id, student_id=student.id, period_id=first.id, programme_id=student.programme_id,
                                study_year=student.study_year, modules=core, status="registered", cleared=True, user_name="Demo"))


LECTURER = ("lecturer@kigali-university.demo.rw", "Didier Nshimiyimana")  # the account site's demo lecturer


def seed_offices(db, business: Business) -> None:
    """The account site's demo admissions and finance officers, named to their offices."""
    for office, name in (("admissions", "Chantal Uwamariya"), ("finance", "Jean de Dieu Nkusi")):
        email = f"{office}@{SLUG}.{EMAIL_DOMAIN}"
        if db.scalar(select(StaffRole.id).where(StaffRole.email == email, StaffRole.office == office)) is None:
            db.add(StaffRole(org_id=business.id, email=email, name=name, office=office, user_name="Demo"))
    db.flush()


ROOMS = [("A101", "Block A, room 101", 60), ("A102", "Block A, room 102", 60), ("B201", "Block B, room 201", 40),
         ("LAB1", "Computer lab 1", 35), ("HALL", "Main hall", 250)]


def seed_timetable(db, business: Business) -> None:
    """Made-up rooms, and a clash-free week for semester 1: each module once, in the smallest room that seats its class."""
    from fastapi import HTTPException

    from .routes.timetable import _check

    if db.scalar(select(Room.id).limit(1)) is not None:
        return
    rooms = [Room(org_id=business.id, code=c, name=n, capacity=cap) for c, n, cap in ROOMS]
    db.add_all(rooms)
    db.flush()
    year = db.scalar(select(AcademicYear).where(AcademicYear.is_current.is_(True)))
    period = db.scalar(select(Period).where(Period.year_id == year.id, Period.position == 1)) if year else None
    if period is None:
        return
    ids = set(db.scalars(select(CurriculumItem.module_id).where(CurriculumItem.period_position == 1)))
    modules = db.scalars(select(Module).where(Module.id.in_(ids)).order_by(Module.code)).all()
    teaching = {t.module_id: t for t in db.scalars(select(Teaching).where(Teaching.period_id == period.id))}
    times = [(time(h, 0), time(h + 2, 0)) for h in (8, 10, 13, 15)]
    by_size = sorted(rooms, key=lambda r: r.capacity)
    for module in modules:
        size = db.scalar(select(func.count(Registration.id)).where(
            Registration.period_id == period.id, Registration.status == "registered",
            Registration.modules.contains([str(module.id)]))) or 0
        fits = [r for r in by_size if r.capacity >= size] or by_size[-1:]
        t = teaching.get(module.id)
        placed = False
        for day in range(1, 6):
            for start, end in times:
                for room in fits:
                    slot = ClassSlot(org_id=business.id, period_id=period.id, module_id=module.id, module=module, weekday=day,
                                     starts_at=start, ends_at=end, room_id=room.id, room=room, kind="lab" if room.code == "LAB1" else "lecture",
                                     lecturer_email=t.lecturer_email if t else None, lecturer_name=t.lecturer_name if t else None,
                                     user_name="Demo")
                    try:
                        with db.no_autoflush:
                            _check(db, period, slot)
                    except HTTPException:
                        continue
                    db.add(slot)
                    db.flush()
                    placed = True
                    break
                if placed:
                    break
            if placed:
                break


def seed_marks(db, business: Business) -> None:
    """The lecturer teaches three first-year BIT modules in semester 1: one sheet published, one waiting for
    approval, one being filled in."""
    if db.scalar(select(Teaching.id).limit(1)) is not None:
        return
    year = db.scalar(select(AcademicYear).where(AcademicYear.is_current.is_(True)))
    period = db.scalar(select(Period).where(Period.year_id == year.id, Period.position == 1)) if year else None
    if period is None:
        return
    rnd = random.Random(f"{SLUG}-marks")
    modules = {m.code: m for m in db.scalars(select(Module).where(Module.code.in_(("CS101", "CS102", "MA101"))))}
    for code, status, filled in (("CS101", "published", 1.0), ("MA101", "submitted", 1.0), ("CS102", "draft", 0.5)):
        module = modules.get(code)
        if module is None:
            continue
        db.add(Teaching(org_id=business.id, period_id=period.id, module_id=module.id, lecturer_email=LECTURER[0],
                        lecturer_name=LECTURER[1]))
        students = list(db.scalars(select(Student).join(Registration, Registration.student_id == Student.id).where(
            Registration.period_id == period.id, Registration.status == "registered",
            Registration.modules.contains([str(module.id)])).order_by(Student.reg_number)))
        if not students:
            continue
        sheet = MarkSheet(org_id=business.id, period_id=period.id, module_id=module.id, parts=module.assessment, status=status,
                          submitted_by=LECTURER[1] if status != "draft" else None, approved_by="Demo" if status == "published" else None,
                          published_by="Demo" if status == "published" else None)
        db.add(sheet)
        db.flush()
        for i, st in enumerate(students):
            if i >= len(students) * filled:
                break
            m = Mark(org_id=business.id, sheet_id=sheet.id, student_id=st.id, updated_by=LECTURER[1],
                     parts={p["name"]: float(rnd.randint(35, 95)) for p in module.assessment})
            results.work_out(m, sheet.parts, results.scale_for(db, st.programme))
            db.add(m)
