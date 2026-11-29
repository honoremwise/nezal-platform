"""Results from published marks, with the university's own grading scale.

- A module mark is the weighted sum of its parts (each out of 100), rounded to one decimal; it is graded on the
  scale of the student's programme (or the university's default scale).
- Absent from the exam: no mark, no grade, counted as not passed.
- A published resit replaces the first result of that module and period (shown as a resit); when the university
  caps resits, a passed resit counts as the lowest passing grade.
- GPA (per period and overall) is the credit-weighted average of grade points; the average mark is the
  credit-weighted average of module marks; the class of award follows the scale (by GPA or by average).
"""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import grading
from .models import GradingScale, Mark, MarkSheet, Module, Period, Programme, Student


def scale_for(db: Session, programme: Programme) -> GradingScale | None:
    if programme.grading_scale_id:
        s = db.get(GradingScale, programme.grading_scale_id)
        if s is not None:
            return s
    return db.scalar(select(GradingScale).where(GradingScale.is_default.is_(True)).limit(1))


def lowest_pass(scale: GradingScale) -> dict | None:
    passing = [b for b in scale.bands if b.get("pass", True)]
    return min(passing, key=lambda b: b["min"]) if passing else None


def work_out(mark: Mark, parts: list[dict], scale: GradingScale | None, resit_cap: bool = False) -> None:
    """Fill in the module mark, grade, points and pass from the parts typed in (a capped resit: see above)."""
    if mark.absent:
        mark.total, mark.grade, mark.points, mark.passed = None, "ABS", Decimal(0), False
        return
    total = grading.module_mark(parts, {k: v for k, v in (mark.parts or {}).items() if v is not None})
    mark.total = total
    if total is None or scale is None:
        mark.grade, mark.points, mark.passed = None, None, None
        return
    band = grading.grade_of(scale.bands, total)
    if resit_cap and band.get("pass", True):
        floor = lowest_pass(scale)
        if floor is not None and total > Decimal(str(floor["min"])):
            band, mark.total = floor, grading.round_mark(Decimal(str(floor["min"])))
    mark.grade, mark.points, mark.passed = band["grade"], Decimal(str(band.get("points", 0))), bool(band.get("pass", True))


def student_results(db: Session, student: Student) -> dict:
    """Every published result of the student, period by period, with GPA, average, credits and class."""
    found = db.execute(
        select(Mark, MarkSheet, Module, Period).join(MarkSheet, MarkSheet.id == Mark.sheet_id)
        .join(Module, Module.id == MarkSheet.module_id).join(Period, Period.id == MarkSheet.period_id)
        .where(Mark.student_id == student.id, MarkSheet.status == "published")
        .order_by(Period.starts_on, Module.code, MarkSheet.attempt)).all()
    latest: dict = {}  # (period, module) -> the row that counts: the latest published sitting (resit) when there is one
    for row in found:
        key = (row[3].id, row[2].id)
        if key not in latest or row[1].attempt > latest[key][1].attempt:
            latest[key] = row
    rows = list(latest.values())
    scale = scale_for(db, student.programme)
    periods: dict[uuid.UUID, dict] = {}
    all_points, all_marks, earned, attempted = [], [], 0, 0
    for mark, sheet, module, period in rows:
        p = periods.setdefault(period.id, {"id": str(period.id), "name": period.name, "year": period.year.name,
                                           "year_id": str(period.year_id),
                                           "modules": [], "_points": [], "_marks": [], "credits": 0, "earned": 0})
        p["modules"].append({"code": module.code, "title": module.title, "credits": module.credits,
                             "mark": f"{mark.total}" if mark.total is not None else None, "grade": mark.grade,
                             "points": f"{mark.points}" if mark.points is not None else None, "passed": mark.passed,
                             "resit": sheet.kind == "resit", "attempt": sheet.attempt})
        if mark.points is not None:
            p["_points"].append((mark.points, module.credits))
            all_points.append((mark.points, module.credits))
        if mark.total is not None or mark.absent:
            value = mark.total if mark.total is not None else Decimal(0)
            p["_marks"].append((value, module.credits))
            all_marks.append((value, module.credits))
        p["credits"] += module.credits
        attempted += module.credits
        if mark.passed:
            p["earned"] += module.credits
            earned += module.credits
    out = []
    for p in periods.values():
        gpa, avg = grading.average(p.pop("_points")), grading.average(p.pop("_marks"))
        out.append({**p, "gpa": f"{gpa}" if gpa is not None else None, "average": f"{avg}" if avg is not None else None})
    gpa, avg = grading.average(all_points), grading.average(all_marks)
    award = None
    if scale is not None:
        award = grading.class_of(scale.classes, gpa if scale.classify_by == "gpa" else avg)
    return {"periods": out, "gpa": f"{gpa}" if gpa is not None else None, "average": f"{avg}" if avg is not None else None,
            "credits_attempted": attempted, "credits_earned": earned,
            "credits_required": student.programme.credits_required, "class": award,
            "scale": scale.name if scale else None, "classify_by": scale.classify_by if scale else None}


def year_summary(res: dict, year_id: uuid.UUID) -> dict:
    """Credits taken and passed, and the GPA, of one academic year (from student_results)."""
    modules = [m for p in res["periods"] if p["year_id"] == str(year_id) for m in p["modules"]]
    attempted = sum(m["credits"] for m in modules)
    earned = sum(m["credits"] for m in modules if m["passed"])
    gpa = grading.average([(Decimal(m["points"]), m["credits"]) for m in modules if m["points"] is not None])
    failed = [m["code"] for m in modules if not m["passed"]]
    return {"credits_attempted": attempted, "credits_earned": earned, "gpa": gpa, "failed": failed}


def outstanding(res: dict) -> list[str]:
    """Modules whose result that counts is not a pass (for graduation)."""
    return [m["code"] for p in res["periods"] for m in p["modules"] if not m["passed"]]
