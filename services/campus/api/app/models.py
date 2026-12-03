"""Nezal Campus data. Every university's rows carry its Nezal organization id (org_id); row-level security keeps
each university to its own rows.

The structure is the university's own: schools (or faculties) hold departments, departments offer programmes and
teach modules; a programme's curriculum says which modules it takes in which year and teaching period. Academic
years are split into whatever teaching periods the university uses (semesters, trimesters, blocks). Grading
scales turn marks into grades and points, and a programme's award into a class.
"""

import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    Time,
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
                 "periods", "students", "intakes", "intake_programmes", "applications", "application_files", "email_log",
                 "fee_structures", "invoices", "payments", "adjustments", "registrations", "teaching", "mark_sheets",
                 "marks", "transcripts",
                 "progressions", "graduations", "transcript_requests")

LEVELS = ("certificate", "diploma", "advanced_diploma", "bachelor", "honours", "postgraduate_diploma", "master",
          "doctorate")
STUDENT_STATUSES = ("active", "suspended", "deferred", "withdrawn", "graduated")
SPONSORS = ("self", "government", "scholarship", "employer", "other")
# submitted -> review -> admitted / waitlisted / rejected; admitted -> accepted / declined (by the applicant);
# accepted -> enrolled (a student record is made); withdrawn by the applicant at any time before a decision.
APPLICATION_STATUSES = ("submitted", "review", "admitted", "waitlisted", "rejected", "accepted", "declined", "enrolled",
                        "withdrawn")
DECIDED = ("admitted", "accepted", "enrolled")  # these take up a place
PAYMENT_METHODS = ("bank_slip", "mobile_money", "bank_transfer", "cash", "other")
PAYMENT_STATUSES = ("pending", "confirmed", "rejected")
ADJUSTMENT_KINDS = ("scholarship", "discount", "waiver", "charge")  # charge adds to what is owed; the others reduce it
CREDITS = ("scholarship", "discount", "waiver")
Money = Numeric(14, 2)
# A mark sheet: the lecturer fills it in (draft) and submits it; the registrar's office approves it (or returns it
# to draft with a note) and publishes it; only published marks count in results and transcripts.
SHEET_STATUSES = ("draft", "submitted", "checked", "approved", "published")
# submitted: waits for the head of department; checked: waits for the dean; approved: waits to be published.
SHEET_KINDS = ("normal", "resit")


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
    # Fees: the currency fees are charged in, and the share of a year's fees to be paid before registering.
    currency: Mapped[str] = mapped_column(String(3), default="RWF", server_default="RWF")
    clearance_percent: Mapped[int] = mapped_column(Integer, default=50, server_default="50")
    invoice_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    receipt_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Student portal: students sign in with their own Nezal account; they may register themselves if allowed.
    portal_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    self_registration: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    registration_approval: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # by the head
    # Resits: a passed resit counts as the lowest passing grade (when true), or as marked.
    resit_cap: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    max_resits: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # resits allowed per module and period
    # Moving up a year: the share of the year's credits to pass, and a lowest year GPA (none: no GPA rule).
    progression_percent: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    progression_min_gpa: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    # Share of a module's classes (in %) a student must attend to sit its exam; None: no rule.
    min_attendance: Mapped[int | None] = mapped_column(Integer)
    transcript_fee: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))  # charged when a student asks for one
    # How to pay (bank accounts, Mobile Money code): shown to students and to applicants paying an application fee.
    payment_instructions: Mapped[str | None] = mapped_column(Text)
    # Late payment: "fixed" (an amount) or "percent" (of what is overdue) per missed instalment, after the grace days.
    late_penalty_kind: Mapped[str | None] = mapped_column(String(8))
    late_penalty_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    late_grace_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    resit_fee: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))  # charged per resit, per module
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
    # The dean (by their Nezal email): approves the school's mark sheets after the head of department.
    dean_email: Mapped[str | None] = mapped_column(String(254))
    dean_name: Mapped[str | None] = mapped_column(String(120))


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_departments_org_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # The head of department: checks the department's mark sheets, approves students' own registrations.
    head_email: Mapped[str | None] = mapped_column(String(254))
    head_name: Mapped[str | None] = mapped_column(String(120))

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
    # Their own Nezal account (a student member of the university, not billed): invited, active, or staff (they
    # already work there and open Campus as staff). None: no account asked for yet.
    account_status: Mapped[str | None] = mapped_column(String(10))
    account_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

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
    application_fee: Mapped[Decimal | None] = mapped_column(Money)  # paid before a decision; None: free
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
    # Application fee: unpaid -> reported (the applicant gave a payment reference) -> paid, or waived by the office.
    fee: Mapped[Decimal | None] = mapped_column(Money)
    fee_status: Mapped[str | None] = mapped_column(String(8))
    fee_reference: Mapped[str | None] = mapped_column(String(80))
    fee_paid_on: Mapped[date | None] = mapped_column(Date)
    fee_handled_by: Mapped[str | None] = mapped_column(String(120))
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


class FeeStructure(Base):
    """What students pay in an academic year: for every programme, or one programme, or one year of study.
    lines: [{"name", "amount", "due_on"}] (amounts as text, due_on an ISO date or null)."""

    __tablename__ = "fee_structures"
    __table_args__ = (
        UniqueConstraint("org_id", "year_id", "name", name="uq_fee_structures_org_year_name"),
        CheckConstraint("study_year IS NULL OR study_year BETWEEN 1 AND 10", name="study_year_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    programme_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"))
    study_year: Mapped[int | None] = mapped_column(Integer)
    lines: Mapped[list] = mapped_column(JSONB, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    year: Mapped[AcademicYear] = relationship()
    programme: Mapped[Programme | None] = relationship()


class Invoice(Base):
    """A student's bill for an academic year, made from a fee structure (its lines are kept as they were)."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("org_id", "number", name="uq_invoices_org_number"),
        UniqueConstraint("student_id", "structure_id", name="uq_invoices_student_structure"),
        CheckConstraint("status IN ('issued', 'cancelled')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    number: Mapped[str] = mapped_column(String(20))
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), index=True)
    year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True)
    structure_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fee_structures.id", ondelete="SET NULL"))
    lines: Mapped[list] = mapped_column(JSONB, default=list)
    total: Mapped[Decimal] = mapped_column(Money)
    due_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="issued")
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    student: Mapped[Student] = relationship()
    year: Mapped[AcademicYear] = relationship()


class Payment(Base):
    """Money a student paid: recorded (pending) from a bank slip, a Mobile Money reference or a bank statement, then
    confirmed by finance (confirmed payments get a receipt number) or rejected."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("status IN ('pending', 'confirmed', 'rejected')", name="status_known"),
        CheckConstraint("method IN ('bank_slip', 'mobile_money', 'bank_transfer', 'cash', 'other')", name="method_known"),
        UniqueConstraint("org_id", "receipt_number", name="uq_payments_org_receipt_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), index=True)
    year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    method: Mapped[str] = mapped_column(String(14))
    reference: Mapped[str | None] = mapped_column(String(80), index=True)  # slip number, Mobile Money or bank reference
    paid_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    note: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(10), default="manual")  # manual or statement
    slip_name: Mapped[str | None] = mapped_column(String(200))
    slip_type: Mapped[str | None] = mapped_column(String(100))
    slip_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    receipt_number: Mapped[str | None] = mapped_column(String(20))
    recorded_by: Mapped[str] = mapped_column(String(120))
    confirmed_by: Mapped[str | None] = mapped_column(String(120))
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    student: Mapped[Student] = relationship()
    year: Mapped[AcademicYear] = relationship()


class Adjustment(Base):
    """A scholarship, discount or waiver (less to pay), or an extra charge (more to pay), for a student's year."""

    __tablename__ = "adjustments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("kind IN ('scholarship', 'discount', 'waiver', 'charge')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), index=True)
    year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    amount: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str] = mapped_column(String(300))
    penalty_for: Mapped[date | None] = mapped_column(Date)  # a late payment charge: the instalment's due date
    resit_sheet_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mark_sheets.id", ondelete="SET NULL"))  # a resit fee
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Registration(Base):
    """A student registered for a teaching period, with the modules they take. Fees decide whether they may
    (the university's clearance share); the registrar may register them anyway, with a reason."""

    __tablename__ = "registrations"
    __table_args__ = (
        UniqueConstraint("student_id", "period_id", name="uq_registrations_student_period"),
        CheckConstraint("status IN ('requested', 'registered', 'cancelled')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="RESTRICT"), index=True)
    programme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"))
    study_year: Mapped[int] = mapped_column(Integer)
    modules: Mapped[list] = mapped_column(JSONB, default=list)  # module ids (text)
    status: Mapped[str] = mapped_column(String(10), default="registered")
    cleared: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())  # fees cleared when registered
    override_reason: Mapped[str | None] = mapped_column(String(300))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    student: Mapped[Student] = relationship()
    period: Mapped[Period] = relationship()


class Teaching(Base):
    """Who teaches a module in a teaching period (a lecturer, by their Nezal email)."""

    __tablename__ = "teaching"
    __table_args__ = (UniqueConstraint("period_id", "module_id", "lecturer_email", name="uq_teaching_period_module_lecturer"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="RESTRICT"), index=True)
    module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("modules.id", ondelete="RESTRICT"), index=True)
    lecturer_email: Mapped[str] = mapped_column(String(254), index=True)
    lecturer_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    module: Mapped[Module] = relationship()
    period: Mapped[Period] = relationship()


class MarkSheet(Base):
    """The marks of a module in a teaching period. parts: the module's assessment when the sheet was started."""

    __tablename__ = "mark_sheets"
    __table_args__ = (
        UniqueConstraint("period_id", "module_id", "kind", "attempt", name="uq_mark_sheets_period_module_kind_attempt"),
        CheckConstraint("status IN ('draft', 'submitted', 'checked', 'approved', 'published')", name="status_known"),
        CheckConstraint("kind IN ('normal', 'resit')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="RESTRICT"), index=True)
    module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("modules.id", ondelete="RESTRICT"), index=True)
    parts: Mapped[list] = mapped_column(JSONB, default=list)
    kind: Mapped[str] = mapped_column(String(8), default="normal", server_default="normal")  # resit: failed students again
    attempt: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 0: the first sitting; 1, 2...: resits
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)
    note: Mapped[str | None] = mapped_column(String(500))  # why it was returned
    checked_by: Mapped[str | None] = mapped_column(String(120))  # the head of department
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    submitted_by: Mapped[str | None] = mapped_column(String(120))
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approved_by: Mapped[str | None] = mapped_column(String(120))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    published_by: Mapped[str | None] = mapped_column(String(120))
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    module: Mapped[Module] = relationship()
    period: Mapped[Period] = relationship()


class Mark(Base):
    """A student's marks in a mark sheet: each part out of 100, the module mark, its grade and points."""

    __tablename__ = "marks"
    __table_args__ = (UniqueConstraint("sheet_id", "student_id", name="uq_marks_sheet_student"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    sheet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mark_sheets.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    parts: Mapped[dict] = mapped_column(JSONB, default=dict)  # {"Coursework": 72, "Final exam": 64.5}
    absent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # missed the exam
    total: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    grade: Mapped[str | None] = mapped_column(String(8))
    points: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    passed: Mapped[bool | None] = mapped_column(Boolean)
    updated_by: Mapped[str] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    student: Mapped[Student] = relationship()


class Transcript(Base):
    """A transcript as issued: what it said is kept, so anyone given its code can check it online."""

    __tablename__ = "transcripts"
    __table_args__ = (UniqueConstraint("code", name="uq_transcripts_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(16))
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    issued_by: Mapped[str] = mapped_column(String(120))
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Progression(Base):
    """What the registrar's office decided for a student at the end of an academic year."""

    __tablename__ = "progressions"
    __table_args__ = (
        UniqueConstraint("student_id", "year_id", name="uq_progressions_student_year"),
        CheckConstraint("decision IN ('progress', 'repeat', 'complete')", name="decision_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True)
    decision: Mapped[str] = mapped_column(String(10))
    from_year: Mapped[int] = mapped_column(Integer)
    to_year: Mapped[int] = mapped_column(Integer)
    credits_attempted: Mapped[int] = mapped_column(Integer)
    credits_earned: Mapped[int] = mapped_column(Integer)
    gpa: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Graduation(Base):
    """A student who graduated: on which list, when, with which result."""

    __tablename__ = "graduations"
    __table_args__ = (UniqueConstraint("student_id", name="uq_graduations_student"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"))
    list_name: Mapped[str] = mapped_column(String(80), index=True)
    graduated_on: Mapped[date] = mapped_column(Date)
    programme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programmes.id", ondelete="RESTRICT"))
    gpa: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    award_class: Mapped[str | None] = mapped_column(String(60))
    credits_earned: Mapped[int] = mapped_column(Integer)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    student: Mapped[Student] = relationship()


class TranscriptRequest(Base):
    """A student asking for an official transcript from the portal."""

    __tablename__ = "transcript_requests"
    __table_args__ = (CheckConstraint("status IN ('requested', 'issued', 'declined')", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(300))
    copies: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="requested", index=True)
    note: Mapped[str | None] = mapped_column(String(500))  # why it was declined
    fee: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    transcript_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transcripts.id", ondelete="SET NULL"))
    handled_by: Mapped[str | None] = mapped_column(String(120))
    handled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    student: Mapped[Student] = relationship()


class StaffRole(Base):
    """A member of staff given an office in Campus by the registrar's office: "admissions" (applications, intakes,
    enrolment) or "finance" (fees, payments, receipts). Matched to the Nezal account by email, like heads and deans."""

    __tablename__ = "staff_roles"
    __table_args__ = (
        UniqueConstraint("org_id", "email", "office", name="uq_staff_roles_org_email_office"),
        CheckConstraint("office IN ('admissions', 'finance')", name="office_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    name: Mapped[str] = mapped_column(String(120))
    office: Mapped[str] = mapped_column(String(12))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AttendanceSession(Base):
    """One class of a module in a teaching period, and who was there (the lecturer's register)."""

    __tablename__ = "attendance_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("modules.id", ondelete="CASCADE"), index=True)
    held_on: Mapped[date] = mapped_column(Date)
    topic: Mapped[str | None] = mapped_column(String(200))
    taken_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class AttendanceMark(Base):
    """A student at a class: present, late (counts as attended), absent, or excused (left out of the count)."""

    __tablename__ = "attendance_marks"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id", name="uq_attendance_marks_session_student"),
        CheckConstraint("status IN ('present', 'late', 'absent', 'excused')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attendance_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(8))


class Room(Base):
    """A teaching room, lab or hall, and how many students it seats."""

    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_rooms_org_code"),
                      CheckConstraint("capacity > 0", name="capacity_positive"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    capacity: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class ClassSlot(Base):
    """A weekly class of a module in a teaching period: day, time, room and lecturer."""

    __tablename__ = "class_slots"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 1 AND 7", name="weekday_known"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        CheckConstraint("kind IN ('lecture', 'tutorial', 'lab')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("modules.id", ondelete="CASCADE"), index=True)
    weekday: Mapped[int] = mapped_column(Integer)  # 1 = Monday
    starts_at: Mapped[time] = mapped_column(Time)
    ends_at: Mapped[time] = mapped_column(Time)
    room_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), index=True)
    lecturer_email: Mapped[str | None] = mapped_column(String(254), index=True)
    lecturer_name: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10), default="lecture")
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    module: Mapped[Module] = relationship()
    room: Mapped[Room | None] = relationship()


from sqlalchemy import Index as _Index  # noqa: E402
from sqlalchemy import text as _sql_text  # noqa: E402


class OutboxEvent(Base):
    """An event for the other Nezal applications, saved with the change it tells about; the events worker sends it.
    Not limited to one business (the worker sends every business's events), and never shown in the app."""

    __tablename__ = "outbox_events"
    __table_args__ = (_Index("ix_outbox_events_unsent", "created_at", postgresql_where=_sql_text("sent_at IS NULL")),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(60))
    org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ProcessedEvent(Base):
    """An event from another application that was handled: one that arrives again is ignored."""

    __tablename__ = "processed_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(60))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
