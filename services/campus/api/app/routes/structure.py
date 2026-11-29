"""/api: the university's structure. Everyone signed in reads it; the registrar's office (Campus managers) changes it.

Schools hold departments; departments offer programmes and teach modules; a programme's curriculum places modules
in a year of study and a teaching period. Academic years have the teaching periods the university uses. Grading
scales are the university's own. Nothing that is in use is deleted: it is turned off instead.
"""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import grading
from ..auth import Person, current_person, manager
from ..models import (LEVELS, AcademicYear, CurriculumItem, Department, GradingScale, Mark, MarkSheet, Module, Period, Programme,
                      Registration, School, Student)
from .api import clean, problem, tenant_db

router = APIRouter(prefix="/api")

Code = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._/-]*$")
Name = Field(min_length=1, max_length=160)


def _get(db: Session, person: Person, model, item_id: uuid.UUID):
    item = db.get(model, item_id)
    if item is None or item.org_id != person.org_id:
        raise problem(404, "not_found")
    return item


def _save(db: Session, field: str = "code"):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "already_exists", field) from None


# ---------- schools and departments ----------

class SchoolIn(BaseModel):
    code: str = Code
    name: str = Name
    is_active: bool = True
    dean_email: EmailStr | None = None
    dean_name: str | None = Field(default=None, max_length=120)


def school_out(s: School) -> dict:
    return {"id": str(s.id), "code": s.code, "name": s.name, "is_active": s.is_active, "dean_email": s.dean_email,
            "dean_name": s.dean_name}


def _approver(email, name) -> tuple[str | None, str | None]:
    """An approver is a Nezal email (and a name to show); none when the email is left empty."""
    if not email:
        return None, None
    return str(email).lower(), clean(name) or str(email).split("@")[0]


@router.get("/schools")
def list_schools(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [school_out(s) for s in db.scalars(select(School).where(School.org_id == person.org_id).order_by(School.name))]


@router.post("/schools", status_code=201)
def create_school(data: SchoolIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = School(org_id=person.org_id, code=data.code.strip().upper(), name=clean(data.name), is_active=data.is_active)
    s.dean_email, s.dean_name = _approver(data.dean_email, data.dean_name)
    db.add(s)
    _save(db)
    return school_out(s)


@router.put("/schools/{school_id}")
def update_school(school_id: uuid.UUID, data: SchoolIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _get(db, person, School, school_id)
    s.code, s.name, s.is_active = data.code.strip().upper(), clean(data.name), data.is_active
    s.dean_email, s.dean_name = _approver(data.dean_email, data.dean_name)
    _save(db)
    return school_out(s)


class DepartmentIn(BaseModel):
    code: str = Code
    name: str = Name
    is_active: bool = True
    school_id: uuid.UUID
    head_email: EmailStr | None = None
    head_name: str | None = Field(default=None, max_length=120)


def department_out(d: Department) -> dict:
    return {"id": str(d.id), "code": d.code, "name": d.name, "is_active": d.is_active, "school_id": str(d.school_id),
            "school": d.school.name, "head_email": d.head_email, "head_name": d.head_name}


@router.get("/departments")
def list_departments(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [department_out(d) for d in db.scalars(select(Department).where(Department.org_id == person.org_id)
                                                  .order_by(Department.name))]


@router.post("/departments", status_code=201)
def create_department(data: DepartmentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    _get(db, person, School, data.school_id)
    d = Department(org_id=person.org_id, school_id=data.school_id, code=data.code.strip().upper(), name=clean(data.name),
                   is_active=data.is_active)
    d.head_email, d.head_name = _approver(data.head_email, data.head_name)
    db.add(d)
    _save(db)
    db.refresh(d)
    return department_out(d)


@router.put("/departments/{department_id}")
def update_department(department_id: uuid.UUID, data: DepartmentIn, person: Person = Depends(manager),
                      db: Session = Depends(tenant_db)):
    d = _get(db, person, Department, department_id)
    _get(db, person, School, data.school_id)
    d.school_id, d.code, d.name, d.is_active = data.school_id, data.code.strip().upper(), clean(data.name), data.is_active
    d.head_email, d.head_name = _approver(data.head_email, data.head_name)
    _save(db)
    db.refresh(d)
    return department_out(d)


# ---------- grading scales ----------

class ScaleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    bands: list[dict]
    classify_by: Literal["gpa", "average"] = "gpa"
    classes: list[dict] = Field(default_factory=list)
    is_default: bool = False


def scale_out(g: GradingScale) -> dict:
    bands = [{**b, "pass": b.get("pass", True)} for b in g.bands]
    return {"id": str(g.id), "name": g.name, "bands": bands, "classify_by": g.classify_by, "classes": g.classes,
            "is_default": g.is_default}


def _scale_values(data: ScaleIn) -> dict:
    try:
        return {"name": clean(data.name), "bands": grading.check_bands(data.bands), "classify_by": data.classify_by,
                "classes": grading.check_classes(data.classes, data.classify_by)}
    except grading.Invalid as exc:
        raise problem(422, str(exc), "bands" if "band" in str(exc) or "grade" in str(exc) else "classes") from None


def _only_default(db: Session, person: Person, keep: GradingScale) -> None:
    if keep.is_default:
        db.execute(update(GradingScale).where(GradingScale.org_id == person.org_id, GradingScale.id != keep.id)
                   .values(is_default=False))


@router.get("/grading-scales")
def list_scales(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [scale_out(g) for g in db.scalars(select(GradingScale).where(GradingScale.org_id == person.org_id)
                                             .order_by(GradingScale.name))]


@router.post("/grading-scales", status_code=201)
def create_scale(data: ScaleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    first = not db.scalar(select(GradingScale.id).where(GradingScale.org_id == person.org_id).limit(1))
    g = GradingScale(org_id=person.org_id, is_default=data.is_default or first, **_scale_values(data))
    db.add(g)
    db.flush()
    _only_default(db, person, g)
    _save(db, "name")
    return scale_out(g)


@router.put("/grading-scales/{scale_id}")
def update_scale(scale_id: uuid.UUID, data: ScaleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = _get(db, person, GradingScale, scale_id)
    for key, value in _scale_values(data).items():
        setattr(g, key, value)
    g.is_default = data.is_default or g.is_default
    _only_default(db, person, g)
    _save(db, "name")
    return scale_out(g)


class TryIn(BaseModel):
    mark: float = Field(ge=0, le=100)


@router.post("/grading-scales/{scale_id}/try")
def try_scale(scale_id: uuid.UUID, data: TryIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The grade a mark gets on this scale (for the registrar to check a scale before using it)."""
    g = _get(db, person, GradingScale, scale_id)
    band = grading.grade_of(g.bands, data.mark)
    return {**band, "pass": band.get("pass", True)}


# ---------- programmes ----------

class ProgrammeIn(BaseModel):
    code: str = Code
    name: str = Name
    department_id: uuid.UUID
    level: Literal[LEVELS]  # type: ignore[valid-type]
    duration_years: int = Field(ge=1, le=10)
    credits_required: int = Field(default=0, ge=0, le=2000)
    grading_scale_id: uuid.UUID | None = None
    is_active: bool = True


def programme_out(p: Programme, students: int | None = None) -> dict:
    return {"id": str(p.id), "code": p.code, "name": p.name, "department_id": str(p.department_id),
            "department": p.department.name, "school": p.department.school.name, "level": p.level,
            "duration_years": p.duration_years, "credits_required": p.credits_required,
            "grading_scale_id": str(p.grading_scale_id) if p.grading_scale_id else None, "is_active": p.is_active,
            **({"students": students} if students is not None else {})}


@router.get("/programmes")
def list_programmes(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    counts = dict(db.execute(select(Student.programme_id, func.count()).where(Student.org_id == person.org_id,
                                                                            Student.status == "active")
                             .group_by(Student.programme_id)).all())
    return [programme_out(p, counts.get(p.id, 0)) for p in db.scalars(
        select(Programme).where(Programme.org_id == person.org_id).order_by(Programme.name))]


def _programme_values(db: Session, person: Person, data: ProgrammeIn) -> dict:
    _get(db, person, Department, data.department_id)
    if data.grading_scale_id:
        _get(db, person, GradingScale, data.grading_scale_id)
    return {"code": data.code.strip().upper(), "name": clean(data.name), "department_id": data.department_id,
            "level": data.level, "duration_years": data.duration_years, "credits_required": data.credits_required,
            "grading_scale_id": data.grading_scale_id, "is_active": data.is_active}


@router.post("/programmes", status_code=201)
def create_programme(data: ProgrammeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    p = Programme(org_id=person.org_id, **_programme_values(db, person, data))
    db.add(p)
    _save(db)
    db.refresh(p)
    return programme_out(p, 0)


@router.put("/programmes/{programme_id}")
def update_programme(programme_id: uuid.UUID, data: ProgrammeIn, person: Person = Depends(manager),
                     db: Session = Depends(tenant_db)):
    p = _get(db, person, Programme, programme_id)
    values = _programme_values(db, person, data)
    taught = db.scalar(select(func.max(CurriculumItem.study_year)).where(CurriculumItem.programme_id == p.id)) or 0
    if values["duration_years"] < taught:
        raise problem(409, "curriculum_beyond_duration", "duration_years")
    for key, value in values.items():
        setattr(p, key, value)
    _save(db)
    db.refresh(p)
    return programme_out(p)


# ---------- modules ----------

class ModuleIn(BaseModel):
    code: str = Code
    title: str = Name
    department_id: uuid.UUID
    credits: int = Field(ge=1, le=120)
    assessment: list[dict] = Field(default_factory=lambda: [{"name": "Coursework", "weight": 40}, {"name": "Final exam", "weight": 60}])
    is_active: bool = True


def module_out(m: Module) -> dict:
    return {"id": str(m.id), "code": m.code, "title": m.title, "department_id": str(m.department_id),
            "department": m.department.name, "credits": m.credits, "assessment": m.assessment, "is_active": m.is_active}


def _module_values(db: Session, person: Person, data: ModuleIn) -> dict:
    _get(db, person, Department, data.department_id)
    try:
        parts = grading.check_assessment(data.assessment)
    except grading.Invalid as exc:
        raise problem(422, str(exc), "assessment") from None
    return {"code": data.code.strip().upper(), "title": clean(data.title), "department_id": data.department_id,
            "credits": data.credits, "assessment": parts, "is_active": data.is_active}


@router.get("/modules")
def list_modules(q: str = "", person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(Module).where(Module.org_id == person.org_id)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(Module.code.ilike(like) | Module.title.ilike(like))
    return [module_out(m) for m in db.scalars(query.order_by(Module.code).limit(500))]


@router.post("/modules", status_code=201)
def create_module(data: ModuleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    m = Module(org_id=person.org_id, **_module_values(db, person, data))
    db.add(m)
    _save(db)
    db.refresh(m)
    return module_out(m)


@router.put("/modules/{module_id}")
def update_module(module_id: uuid.UUID, data: ModuleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    m = _get(db, person, Module, module_id)
    for key, value in _module_values(db, person, data).items():
        setattr(m, key, value)
    _refresh_sheets(db, m)
    _save(db)
    db.refresh(m)
    return module_out(m)


def _refresh_sheets(db: Session, module: Module) -> None:
    """Mark sheets still being filled in take the module's new assessment; marks for parts that no longer exist are
    dropped and every module mark is worked out again. Sheets already submitted keep the weights they were sent with."""
    from .. import results
    sheets = db.scalars(select(MarkSheet).where(MarkSheet.module_id == module.id, MarkSheet.kind == "normal",
                                                MarkSheet.status == "draft")).all()
    names = {p["name"] for p in module.assessment}
    for sheet in sheets:
        if sheet.parts == module.assessment:
            continue
        sheet.parts = module.assessment
        scales: dict = {}
        for mark in db.scalars(select(Mark).where(Mark.sheet_id == sheet.id)):
            mark.parts = {k: v for k, v in (mark.parts or {}).items() if k in names}
            student = mark.student
            if student.programme_id not in scales:
                scales[student.programme_id] = results.scale_for(db, student.programme)
            results.work_out(mark, sheet.parts, scales[student.programme_id])


# ---------- curriculum ----------

class CurriculumLine(BaseModel):
    module_id: uuid.UUID
    study_year: int = Field(ge=1, le=10)
    period_position: int = Field(ge=1, le=6)
    kind: Literal["core", "elective"] = "core"


def curriculum_out(db: Session, p: Programme) -> dict:
    items = db.scalars(select(CurriculumItem).where(CurriculumItem.programme_id == p.id)
                       .order_by(CurriculumItem.study_year, CurriculumItem.period_position)).all()
    lines = sorted(items, key=lambda i: (i.study_year, i.period_position, i.kind != "core", i.module.code))
    core = sum(i.module.credits for i in items if i.kind == "core")
    return {"programme": programme_out(p), "credits_core": core, "lines": [
        {"module_id": str(i.module_id), "code": i.module.code, "title": i.module.title, "credits": i.module.credits,
         "study_year": i.study_year, "period_position": i.period_position, "kind": i.kind} for i in lines]}


@router.get("/programmes/{programme_id}/curriculum")
def get_curriculum(programme_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return curriculum_out(db, _get(db, person, Programme, programme_id))


@router.put("/programmes/{programme_id}/curriculum")
def save_curriculum(programme_id: uuid.UUID, lines: list[CurriculumLine], person: Person = Depends(manager),
                    db: Session = Depends(tenant_db)):
    """The whole curriculum at once (what the screen shows is what is kept)."""
    p = _get(db, person, Programme, programme_id)
    if len({line.module_id for line in lines}) != len(lines):
        raise problem(422, "module_twice", "lines")
    for line in lines:
        _get(db, person, Module, line.module_id)
        if line.study_year > p.duration_years:
            raise problem(422, "beyond_duration", "lines")
    for old in db.scalars(select(CurriculumItem).where(CurriculumItem.programme_id == p.id)):
        db.delete(old)
    db.flush()
    for line in lines:
        db.add(CurriculumItem(org_id=person.org_id, programme_id=p.id, module_id=line.module_id,
                              study_year=line.study_year, period_position=line.period_position, kind=line.kind))
    db.commit()
    return curriculum_out(db, p)


# ---------- academic years and teaching periods ----------

class PeriodIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    starts_on: date
    ends_on: date


class YearIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    starts_on: date
    ends_on: date
    is_current: bool = False
    periods: list[PeriodIn] = Field(default_factory=list, max_length=6)


def year_out(y: AcademicYear) -> dict:
    return {"id": str(y.id), "name": y.name, "starts_on": y.starts_on.isoformat(), "ends_on": y.ends_on.isoformat(),
            "is_current": y.is_current, "periods": [
                {"id": str(p.id), "position": p.position, "name": p.name, "starts_on": p.starts_on.isoformat(),
                 "ends_on": p.ends_on.isoformat()} for p in y.periods]}


def _check_year(data: YearIn) -> None:
    if data.ends_on <= data.starts_on:
        raise problem(422, "ends_before_start", "ends_on")
    last = None
    for i, p in enumerate(data.periods):
        if p.ends_on <= p.starts_on or p.starts_on < data.starts_on or p.ends_on > data.ends_on:
            raise problem(422, "period_outside_year", f"periods.{i}")
        if last is not None and p.starts_on <= last:
            raise problem(422, "periods_overlap", f"periods.{i}")
        last = p.ends_on


def _apply_year(db: Session, person: Person, y: AcademicYear, data: YearIn) -> None:
    _check_year(data)
    y.name, y.starts_on, y.ends_on, y.is_current = clean(data.name), data.starts_on, data.ends_on, data.is_current
    # Periods are kept by position (registrations point at them); extra ones go, unless students registered there.
    have = {p.position: p for p in y.periods}
    for position, old in have.items():
        if position > len(data.periods):
            if db.scalar(select(Registration.id).where(Registration.period_id == old.id).limit(1)):
                raise problem(409, "period_in_use", f"periods.{position - 1}")
            y.periods.remove(old)
    db.flush()
    for i, p in enumerate(data.periods):
        period = have.get(i + 1)
        if period is None:
            y.periods.append(Period(org_id=person.org_id, position=i + 1, name=clean(p.name), starts_on=p.starts_on,
                                    ends_on=p.ends_on))
        else:
            period.name, period.starts_on, period.ends_on = clean(p.name), p.starts_on, p.ends_on
    if data.is_current:
        db.flush()
        db.execute(update(AcademicYear).where(AcademicYear.org_id == person.org_id, AcademicYear.id != y.id)
                   .values(is_current=False))


@router.get("/years")
def list_years(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [year_out(y) for y in db.scalars(select(AcademicYear).where(AcademicYear.org_id == person.org_id)
                                            .order_by(AcademicYear.starts_on.desc()))]


@router.post("/years", status_code=201)
def create_year(data: YearIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    y = AcademicYear(org_id=person.org_id)
    db.add(y)
    _apply_year(db, person, y, data)
    _save(db, "name")
    return year_out(y)


@router.put("/years/{year_id}")
def update_year(year_id: uuid.UUID, data: YearIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    y = _get(db, person, AcademicYear, year_id)
    _apply_year(db, person, y, data)
    _save(db, "name")
    return year_out(y)


# ---------- everything at once (the structure screen) ----------

@router.get("/structure")
def structure(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return {"schools": list_schools(person, db), "departments": list_departments(person, db),
            "programmes": list_programmes(person, db), "grading_scales": list_scales(person, db),
            "years": list_years(person, db), "levels": list(LEVELS)}
