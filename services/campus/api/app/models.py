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
    LargeBinary,
    MetaData,
    String,
    Text,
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
                 "periods", "students", "intakes", "intake_programmes", "applications", "application_files", "email_log")

LEVELS = ("certificate", "diploma", "advanced_diploma", "bachelor", "honours", "postgraduate_diploma", "master",
          "doctorate")
STUDENT_STATUSES = ("active", "suspended", "deferred", "withdrawn", "graduated")
SPONSORS = ("self", "government", "scholarship", "employer", "other")
# submitted -> review -> admitted / waitlisted / rejected; admitted -> accepted / declined (by the applicant);
# accepted -> enrolled (a student record is made); withdrawn by the applicant at any time before a decision.
APPLICATION_STATUSES = ("submitted", "review", "admitted", "waitlisted", "rejected", "accepted", "declined", "enrolled",
                        "withdrawn")
DECIDED = ("admitted", "accepted", "enrolled")  # these take up a place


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
    application_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Admissions: dates of intakes are the university's own days; letters are signed by this person.
    timezone: Mapped[str] = mapped_column(String(40), default="Africa/Kigali", server_default="Africa/Kigali")
    emails_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    admissions_email: Mapped[str | None] = mapped_column(String(254))  # where applicants' replies go
    signatory_name: Mapped[str | None] = mapped_column(String(120))
    signatory_title: Mapped[str | None] = mapped_column(String(120))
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


class Intake(Base):
    """A round of admissions (e.g. "September 2027"): when the form is open, which programmes take applicants and
    how many, and which documents applicants send."""

    __tablename__ = "intakes"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_intakes_org_name"),
        CheckConstraint("closes_on >= opens_on", name="dates_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    opens_on: Mapped[date] = mapped_column(Date)
    closes_on: Mapped[date] = mapped_column(Date)
    classes_start_on: Mapped[date | None] = mapped_column(Date)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    instructions: Mapped[str | None] = mapped_column(Text)  # shown above the form
    letter_note: Mapped[str | None] = mapped_column(Text)  # added to admission letters (reporting, what to bring)
    # The documents asked for: [{"key", "name", "required"}]
    requirements: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    programmes: Mapped[list["IntakeProgramme"]] = relationship(back_populates="intake", cascade="all, delete-orphan",
                                                               order_by="IntakeProgramme.created_at")


class IntakeProgramme(Base):
    """A programme taking applicants in an intake, with its number of places (none: no limit)."""

    __tablename__ = "intake_programmes"
    __table_args__ = (
        UniqueConstraint("intake_id", "programme_id", name="uq_intake_programmes_intake_programme"),
        CheckConstraint("places IS NULL OR places >= 0", name="places_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    intake_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("intakes.id", ondelete="CASCADE"), index=True)
    programme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"), index=True)
    places: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    intake: Mapped[Intake] = relationship(back_populates="programmes")
    programme: Mapped[Programme] = relationship()


class Application(Base):
    """Someone's application to an intake, sent from the public form. The applicant follows it with a secret link."""

    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("org_id", "number", name="uq_applications_org_number"),
        UniqueConstraint("token", name="uq_applications_token"),
        CheckConstraint(
            "status IN ('submitted', 'review', 'admitted', 'waitlisted', 'rejected', 'accepted', 'declined', 'enrolled', "
            "'withdrawn')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    intake_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("intakes.id", ondelete="RESTRICT"), index=True)
    number: Mapped[str] = mapped_column(String(20))  # APP-2027-00001
    token: Mapped[str] = mapped_column(String(43))
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    other_names: Mapped[str | None] = mapped_column(String(80))
    gender: Mapped[str | None] = mapped_column(String(10))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    national_id: Mapped[str | None] = mapped_column(String(40))
    nationality: Mapped[str | None] = mapped_column(String(60))
    email: Mapped[str] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(String(300))
    guardian_name: Mapped[str | None] = mapped_column(String(120))
    guardian_phone: Mapped[str | None] = mapped_column(String(32))
    previous_school: Mapped[str | None] = mapped_column(String(160))
    qualification: Mapped[str | None] = mapped_column(String(160))  # e.g. "Advanced level certificate, 2026"
    results: Mapped[str | None] = mapped_column(Text)  # subjects and grades, as the applicant writes them
    sponsor: Mapped[str] = mapped_column(String(12), default="self")
    locale: Mapped[str] = mapped_column(String(5), default="en")  # the language of the emails to the applicant
    first_choice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"), index=True)
    second_choice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(12), default="submitted", index=True)
    admitted_programme_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"))
    decision_note: Mapped[str | None] = mapped_column(Text)  # shown to the applicant
    staff_note: Mapped[str | None] = mapped_column(Text)  # for the admissions office only
    decided_by: Mapped[str | None] = mapped_column(String(120))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    responded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # the applicant accepted or declined
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    intake: Mapped[Intake] = relationship()
    first_choice: Mapped[Programme] = relationship(foreign_keys=[first_choice_id])
    second_choice: Mapped[Programme | None] = relationship(foreign_keys=[second_choice_id])
    admitted_programme: Mapped[Programme | None] = relationship(foreign_keys=[admitted_programme_id])

    @property
    def full_name(self) -> str:
        return " ".join(x for x in (self.first_name, self.other_names, self.last_name) if x)


class ApplicationFile(Base):
    """A document an applicant sent (uploaded first, then joined to the application with its claim)."""

    __tablename__ = "application_files"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    requirement: Mapped[str | None] = mapped_column(String(40))  # the requirement's key
    claim: Mapped[str] = mapped_column(String(43))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class EmailLog(Base):
    """Emails sent to applicants, one per key (so the same email never goes twice)."""

    __tablename__ = "email_log"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(40))
    to: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
