"""Nezal Campus data. Every university's rows carry its Nezal organization id (org_id); row-level security keeps
each university to its own rows.

The structure is the university's own: schools (or faculties) hold departments, departments offer programmes and
teach modules; a programme's curriculum says which modules it takes in which year and teaching period. Academic
years are split into whatever teaching periods the university uses (semesters, trimesters, blocks). Grading
scales turn marks into grades and points, and a programme's award into a class.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    TypeDecorator,
    UniqueConstraint,
    Uuid,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

TENANT_TABLES = ("schools", "departments", "grading_scales", "programmes", "modules", "curriculum", "academic_years",
                 "periods", "students")

LEVELS = ("certificate", "diploma", "advanced_diploma", "bachelor", "honours", "postgraduate_diploma", "master",
          "doctorate")
STUDENT_STATUSES = ("active", "suspended", "deferred", "withdrawn", "graduated")
SPONSORS = ("self", "government", "scholarship", "employer", "other")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Always stored and read back as a timezone-aware UTC time."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Business(Base):
    """This product's copy of a Nezal organization (the university), refreshed at every sign-in."""

    __tablename__ = "businesses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # the Nezal organization id
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    # Registration numbers: {year} the intake year, {seq} the next number, {programme} the programme code.
    reg_number_format: Mapped[str] = mapped_column(String(60), default="{year}/{seq:05d}", server_default="{year}/{seq:05d}")
    student_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class School(Base):
    """A school or faculty."""

    __tablename__ = "schools"
    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_schools_org_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_departments_org_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    school: Mapped[School] = relationship()


class GradingScale(Base):
    """How marks become grades, and averages become the class of an award. Each university writes its own.
    bands: [{"min": 70, "grade": "A", "points": 4.0, "pass": true}, ...] (highest first, marks out of 100)
    classes: [{"min": 3.5, "name": "First class"}, ...] on the GPA ("gpa") or the average mark ("average")."""

    __tablename__ = "grading_scales"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_grading_scales_org_name"),
        CheckConstraint("classify_by IN ('gpa', 'average')", name="classify_by_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    bands: Mapped[list] = mapped_column(JSONB, default=list)
    classify_by: Mapped[str] = mapped_column(String(8), default="gpa")
    classes: Mapped[list] = mapped_column(JSONB, default=list)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Programme(Base):
    __tablename__ = "programmes"
    __table_args__ = (
        UniqueConstraint("org_id", "code", name="uq_programmes_org_code"),
        CheckConstraint("duration_years BETWEEN 1 AND 10", name="duration_range"),
        CheckConstraint("credits_required >= 0", name="credits_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(160))
    level: Mapped[str] = mapped_column(String(24))
    duration_years: Mapped[int] = mapped_column(Integer)
    credits_required: Mapped[int] = mapped_column(Integer, default=0)
    grading_scale_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("grading_scales.id", ondelete="SET NULL"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    department: Mapped[Department] = relationship()


class Module(Base):
    """A taught unit (also called a course or course unit), with its credits and how it is assessed.
    assessment: [{"name": "Coursework", "weight": 40}, {"name": "Final exam", "weight": 60}] (weights add up to 100)."""

    __tablename__ = "modules"
    __table_args__ = (
        UniqueConstraint("org_id", "code", name="uq_modules_org_code"),
        CheckConstraint("credits > 0 AND credits <= 120", name="credits_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(160))
    credits: Mapped[int] = mapped_column(Integer)
    assessment: Mapped[list] = mapped_column(JSONB, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    department: Mapped[Department] = relationship()


class CurriculumItem(Base):
    """A module in a programme: in which year of study and which teaching period of that year, core or elective."""

    __tablename__ = "curriculum"
    __table_args__ = (
        UniqueConstraint("programme_id", "module_id", name="uq_curriculum_programme_module"),
        CheckConstraint("kind IN ('core', 'elective')", name="kind_known"),
        CheckConstraint("study_year BETWEEN 1 AND 10 AND period_position BETWEEN 1 AND 6", name="place_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    programme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programmes.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("modules.id", ondelete="RESTRICT"), index=True)
    study_year: Mapped[int] = mapped_column(Integer)
    period_position: Mapped[int] = mapped_column(Integer)  # 1 = the year's first teaching period
    kind: Mapped[str] = mapped_column(String(8), default="core")

    module: Mapped[Module] = relationship()


class AcademicYear(Base):
    __tablename__ = "academic_years"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_academic_years_org_name"),
        CheckConstraint("ends_on > starts_on", name="ends_after_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))  # "2026/2027"
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)

    periods: Mapped[list["Period"]] = relationship(back_populates="year", order_by="Period.position",
                                                   cascade="all, delete-orphan")


class Period(Base):
    """A teaching period of an academic year: a semester, trimester or block, as the university calls it."""

    __tablename__ = "periods"
    __table_args__ = (
        UniqueConstraint("year_id", "position", name="uq_periods_year_position"),
        CheckConstraint("ends_on > starts_on", name="ends_after_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(40))  # "Semester 1"
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)

    year: Mapped[AcademicYear] = relationship(back_populates="periods")


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("org_id", "reg_number", name="uq_students_org_reg_number"),
        CheckConstraint("status IN ('active', 'suspended', 'deferred', 'withdrawn', 'graduated')", name="status_known"),
        CheckConstraint("study_year BETWEEN 1 AND 10", name="study_year_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    reg_number: Mapped[str] = mapped_column(String(40))
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    other_names: Mapped[str | None] = mapped_column(String(80))
    gender: Mapped[str | None] = mapped_column(String(10))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    national_id: Mapped[str | None] = mapped_column(String(40))  # or passport number
    nationality: Mapped[str | None] = mapped_column(String(60))
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(String(300))
    guardian_name: Mapped[str | None] = mapped_column(String(120))
    guardian_phone: Mapped[str | None] = mapped_column(String(32))
    programme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"), index=True)
    study_year: Mapped[int] = mapped_column(Integer, default=1)
    intake: Mapped[str | None] = mapped_column(String(40))  # "September 2026"
    admitted_on: Mapped[date | None] = mapped_column(Date)
    sponsor: Mapped[str] = mapped_column(String(12), default="self")
    status: Mapped[str] = mapped_column(String(10), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    user_name: Mapped[str] = mapped_column(String(120))  # who last saved the record

    programme: Mapped[Programme] = relationship()

    @property
    def full_name(self) -> str:
        return " ".join(x for x in (self.first_name, self.other_names, self.last_name) if x)
