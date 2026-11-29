"""Attendance figures, shared by the registers, mark sheets and the student portal.

A student's attendance in a module = classes attended (present or late) / classes counted (all classes they were
on the register for, less those they were excused from). Below the university's minimum, they are flagged:
the registrar's office decides what that means (e.g. not allowed to sit the exam).
"""

import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .models import AttendanceMark, AttendanceSession

ATTENDED = ("present", "late")


def rates(db: Session, period_id: uuid.UUID, module_id: uuid.UUID, student_ids=None) -> dict[uuid.UUID, dict]:
    """{student_id: {"attended", "counted", "rate"}} for a module in a period; rate in % with one decimal, or None."""
    attended = func.sum(case((AttendanceMark.status.in_(ATTENDED), 1), else_=0))
    counted = func.sum(case((AttendanceMark.status != "excused", 1), else_=0))
    query = (select(AttendanceMark.student_id, attended, counted)
             .join(AttendanceSession, AttendanceSession.id == AttendanceMark.session_id)
             .where(AttendanceSession.period_id == period_id, AttendanceSession.module_id == module_id)
             .group_by(AttendanceMark.student_id))
    if student_ids is not None:
        query = query.where(AttendanceMark.student_id.in_(list(student_ids)))
    out = {}
    for sid, a, c in db.execute(query):
        a, c = int(a or 0), int(c or 0)
        rate = (Decimal(a * 100) / c).quantize(Decimal("0.1"), ROUND_HALF_UP) if c else None
        out[sid] = {"attended": a, "counted": c, "rate": rate}
    return out


def summary(figures: dict | None, minimum: int | None) -> dict:
    """What a screen shows for one student: the rate, and whether it is below the university's minimum."""
    rate = figures["rate"] if figures else None
    return {"attended": figures["attended"] if figures else 0, "counted": figures["counted"] if figures else 0,
            "rate": f"{rate}" if rate is not None else None,
            "below": minimum is not None and rate is not None and rate < minimum}
