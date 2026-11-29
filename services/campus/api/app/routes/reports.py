"""/api/reports: figures for the registrar, finance and management (Campus managers). Each report also comes as
CSV (?format=csv) to open in a spreadsheet.

- enrolment: students per programme and year of study, by status, gender and who pays;
- applications: an intake's applications per first-choice programme, by where they are;
- payments: confirmed payments of an academic year per month and per way of paying;
- pass_rates: published results of a teaching period per module.
"""

import csv
import io
import uuid
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from .. import fees
from ..auth import Person, manager
from ..models import (APPLICATION_STATUSES, PAYMENT_METHODS, SPONSORS, STUDENT_STATUSES, AcademicYear, Application, Intake,
                      Mark, MarkSheet, Module, Payment, Period, Programme, Student)
from .offices import admissions_office, finance_office
from .api import problem, tenant_db

router = APIRouter(prefix="/api/reports")


def _out(name: str, columns: list[str], rows: list[dict], extra: dict, format: str):
    if format != "csv":
        return {"columns": columns, "rows": rows, **extra}
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: ("" if v is None else v) for k, v in row.items()})
    return Response("﻿" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@router.get("/enrolment")
def enrolment(format: str = "json", person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    programmes = {p.id: p for p in db.scalars(select(Programme))}
    groups: dict = defaultdict(lambda: defaultdict(int))
    for pid, year, status, gender, sponsor, n in db.execute(
            select(Student.programme_id, Student.study_year, Student.status, Student.gender, Student.sponsor, func.count())
            .group_by(Student.programme_id, Student.study_year, Student.status, Student.gender, Student.sponsor)).all():
        g = groups[(pid, year)]
        g[status] += n
        g["total"] += n
        if status == "active":
            g[f"gender_{gender or 'unknown'}"] += n
            g[f"sponsor_{sponsor}"] += n
    rows = []
    for (pid, year), g in sorted(groups.items(), key=lambda kv: (programmes[kv[0][0]].code, kv[0][1])):
        rows.append({"programme": programmes[pid].code, "name": programmes[pid].name, "study_year": year, "total": g["total"],
                     **{s: g[s] for s in STUDENT_STATUSES},
                     **{f"gender_{x}": g[f"gender_{x}"] for x in ("female", "male", "other", "unknown")},
                     **{f"sponsor_{x}": g[f"sponsor_{x}"] for x in SPONSORS}})
    columns = ["programme", "name", "study_year", "total", *STUDENT_STATUSES, "gender_female", "gender_male", "gender_other",
               "gender_unknown", *[f"sponsor_{x}" for x in SPONSORS]]
    totals = {c: sum(r[c] for r in rows) for c in columns[3:]}
    return _out("enrolment", columns, rows, {"totals": totals}, format)


@router.get("/applications")
def applications(intake_id: uuid.UUID | None = None, format: str = "json", person: Person = Depends(admissions_office),
                 db: Session = Depends(tenant_db)):
    intake = db.get(Intake, intake_id) if intake_id else db.scalar(select(Intake).order_by(Intake.opens_on.desc()).limit(1))
    if intake is None or intake.org_id != person.org_id:
        raise problem(404, "not_found")
    counts: dict = defaultdict(lambda: defaultdict(int))
    for pid, status, n in db.execute(select(Application.first_choice_id, Application.status, func.count())
                                     .where(Application.intake_id == intake.id)
                                     .group_by(Application.first_choice_id, Application.status)).all():
        counts[pid][status] += n
        counts[pid]["total"] += n
    places = {o.programme_id: o.places for o in intake.programmes}
    rows = []
    for o in intake.programmes:
        c = counts.get(o.programme_id, {})
        rows.append({"programme": o.programme.code, "name": o.programme.name, "places": o.places, "total": c.get("total", 0),
                     **{s: c.get(s, 0) for s in APPLICATION_STATUSES}})
    columns = ["programme", "name", "places", "total", *APPLICATION_STATUSES]
    totals = {c: sum(r[c] for r in rows) for c in ["total", *APPLICATION_STATUSES]}
    return _out("applications", columns, rows, {"intake": {"id": str(intake.id), "name": intake.name}, "totals": totals,
                                                "with_places": sum(1 for v in places.values() if v is not None)}, format)


@router.get("/payments")
def payments(year_id: uuid.UUID | None = None, format: str = "json", person: Person = Depends(finance_office),
             db: Session = Depends(tenant_db)):
    y = db.get(AcademicYear, year_id) if year_id else db.scalar(
        select(AcademicYear).order_by(AcademicYear.is_current.desc(), AcademicYear.starts_on.desc()).limit(1))
    if y is None or y.org_id != person.org_id:
        raise problem(404, "not_found")
    month = func.to_char(Payment.paid_on, "YYYY-MM")
    by_month: dict = defaultdict(lambda: {"count": 0, "total": Decimal(0), **{m: Decimal(0) for m in PAYMENT_METHODS}})
    for m, method, n, total in db.execute(select(month, Payment.method, func.count(), func.sum(Payment.amount))
                                          .where(Payment.year_id == y.id, Payment.status == "confirmed")
                                          .group_by(month, Payment.method)).all():
        row = by_month[m]
        row["count"] += n
        row["total"] += total
        row[method] += total
    rows = [{"month": m, "count": r["count"], "total": fees.text(r["total"]), **{k: fees.text(r[k]) for k in PAYMENT_METHODS}}
            for m, r in sorted(by_month.items())]
    columns = ["month", "count", "total", *PAYMENT_METHODS]
    total = sum((r["total"] for r in by_month.values()), Decimal(0))
    pending = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.year_id == y.id, Payment.status == "pending"))
    return _out("payments", columns, rows, {"year": {"id": str(y.id), "name": y.name}, "total": fees.text(total),
                                            "pending": fees.text(Decimal(pending or 0))}, format)


@router.get("/pass-rates")
def pass_rates(period_id: uuid.UUID | None = None, format: str = "json", person: Person = Depends(manager),
               db: Session = Depends(tenant_db)):
    period = db.get(Period, period_id) if period_id else db.scalar(
        select(Period).join(MarkSheet, MarkSheet.period_id == Period.id).where(MarkSheet.status == "published")
        .order_by(Period.starts_on.desc()).limit(1))
    if period is None:
        return _out("pass_rates", [], [], {"period": None}, format)
    if period.org_id != person.org_id:
        raise problem(404, "not_found")
    rows = []
    for sheet, module in db.execute(select(MarkSheet, Module).join(Module, Module.id == MarkSheet.module_id)
                                    .where(MarkSheet.period_id == period.id, MarkSheet.status == "published")
                                    .order_by(Module.code)).all():
        marks = list(db.scalars(select(Mark).where(Mark.sheet_id == sheet.id)))
        passed = sum(1 for m in marks if m.passed)
        absent = sum(1 for m in marks if m.absent)
        values = [m.total for m in marks if m.total is not None]
        grades: dict = defaultdict(int)
        for m in marks:
            if m.grade:
                grades[m.grade] += 1
        rows.append({"module": module.code, "title": module.title, "students": len(marks), "passed": passed,
                     "failed": len(marks) - passed - absent, "absent": absent,
                     "pass_rate": round(100 * passed / len(marks)) if marks else None,
                     "average": f"{(sum(values) / len(values)).quantize(Decimal('0.1'))}" if values else None,
                     "grades": " ".join(f"{g}:{n}" for g, n in sorted(grades.items()))})
    columns = ["module", "title", "students", "passed", "failed", "absent", "pass_rate", "average", "grades"]
    return _out("pass_rates", columns, rows, {"period": {"id": str(period.id), "name": period.name, "year": period.year.name}},
                format)


_ = extract  # kept for reports by year later
