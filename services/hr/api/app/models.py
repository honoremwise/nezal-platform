"""HR data. Every business's rows carry its Nezal organization id (org_id).

Row-level security in PostgreSQL makes each request see only its own business's rows,
in addition to the org_id filter every query adds.
"""

import uuid
from datetime import date, datetime, time, timezone

from sqlalchemy import (
    LargeBinary,
    Boolean,
    Text,
    LargeBinary,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Float,
    Integer,
    MetaData,
    String,
    Time,
    TypeDecorator,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import false, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import Index
from sqlalchemy import text as sql_text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

TENANT_TABLES = ("departments", "employees", "contracts", "leave_types", "leave_requests", "holidays", "attendance",
                 "documents", "checklists", "checklist_items", "tasks", "jobs", "applicants", "applicant_notes",
                 "goals", "review_cycles", "reviews", "courses", "trainings", "assets", "asset_events",
                 "announcements", "surveys", "survey_responses", "payroll_runs", "payslips", "pay_groups", "overtime", "pay_items", "positions", "position_items", "employee_charges", "scale_values",
                 "course_sessions", "course_materials", "enrollments", "quiz_questions", "quiz_attempts", "goal_milestones", "goal_comments", "email_log",
                 "sign_documents", "signatures", "pay_changes", "pay_change_steps",
                 "feedback_requests", "feedback_givers", "benefit_plans", "benefit_enrollments", "custom_fields",
                 "hr_roles", "change_log", "access_log", "hr_sessions", "notifications", "consultant_payments", "timesheets")
JOB_STATUSES = ("draft", "open", "closed")
STAGES = ("new", "screening", "interview", "offer", "hired", "rejected")
DOCUMENT_KINDS = ("contract", "id", "certificate", "cv", "other")
TASK_ASSIGNEES = ("hr", "manager", "employee")
GENDERS = ("female", "male")
EMPLOYEE_STATUSES = ("active", "left")
CONTRACT_KINDS = ("permanent", "fixed_term", "casual", "internship", "consultant")
LEAVE_STATUSES = ("pending", "approved", "rejected", "cancelled")
ATTENDANCE_STATUSES = ("present", "late", "half_day", "absent", "off")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Timestamps are stored with a time zone and always come back in UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            raise ValueError("naive datetime")
        return value

    def process_result_value(self, value, dialect):
        return value.astimezone(timezone.utc) if value is not None else None


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Business(Base):
    """This product's copy of a Nezal business (the id is the Nezal organization id)."""

    __tablename__ = "businesses"
    __table_args__ = (
        CheckConstraint("annual_leave_days >= 0 AND annual_leave_days <= 60", name="annual_leave_range"),
        CheckConstraint("retention_years IS NULL OR (retention_years >= 1 AND retention_years <= 50)", name="retention_range"),
        CheckConstraint("payroll_auto_day IS NULL OR (payroll_auto_day >= 1 AND payroll_auto_day <= 28)", name="payroll_auto_day_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    # Working days, Monday=1 ... Sunday=7 (leave counts only these, minus public holidays).
    work_days: Mapped[str] = mapped_column(String(13), default="1,2,3,4,5")
    annual_leave_days: Mapped[int] = mapped_column(Integer, default=18)
    checklists_added: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Email reminders and notices: on or off for the whole company, and where HR's notices go.
    emails_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    hr_email: Mapped[str | None] = mapped_column(String(254))
    # Two people for money: the one who prepares a payroll does not approve it; a change of someone's bank or
    # mobile money details waits for a second person before payments use it.
    two_person_payroll: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    confirm_payment_changes: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # The bank / mobile money payment file: {"columns": [...], "delimiter": ",", "header": true}; empty: the default.
    payment_file: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Account codes for the accountant's payroll journal, by line (e.g. {"salaries": "6411", "net_pay": "4210"}).
    journal_accounts: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Who approves pay changes, in order: "department_head" (head of the new position's department, for moves), "hr",
    # "owner" (the CEO). Only HR asks.
    pay_change_steps: Mapped[list] = mapped_column(JSONB, default=lambda: ["department_head", "owner"],
                                                   server_default='["department_head", "owner"]')
    # Who approves a payroll, in order: "hr" (an HR manager), "owner" (the CEO / business owner). Whoever made or
    # last changed the payroll never approves it, and each step is a different person.
    payroll_steps: Mapped[list] = mapped_column(JSONB, default=lambda: ["hr", "owner"], server_default='["hr", "owner"]')
    # Or by name: {"initiators": [emails], "steps": [{"name": "Finance manager", "emails": [...]}, {"name": "CEO", ...}]}.
    # An initiator checks the month's payroll (made automatically or by hand) and submits it; then each step in order.
    payroll_people: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # The day of the month the month's payroll is made automatically (empty: made by hand only).
    payroll_auto_day: Mapped[int | None] = mapped_column(Integer, default=25, server_default="25")
    # Unpaid break taken off a day's clocked time when the day is 5 hours or more (people paid by the hour).
    break_minutes: Mapped[int] = mapped_column(Integer, default=60, server_default="60")
    # Gate attendance: arriving after work_starts + late_after_minutes is "late".
    work_starts: Mapped[time] = mapped_column(Time, default=time(8, 0), server_default="08:00")
    late_after_minutes: Mapped[int] = mapped_column(Integer, default=15, server_default="15")
    # Former staff: their identity is erased this many years after they left (empty: kept until erased by hand).
    retention_years: Mapped[int | None] = mapped_column(Integer)
    # How the company's payslips look: {"color": "#0b7a5c", "address", "tin", "rssb", "phone", "email", "footer",
    # "signer_name", "signer_title", "hide_brand": bool}; empty: Nezal's default look. The logo is a JPEG.
    payslip_design: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    payslip_logo: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    @property
    def working_days(self) -> set[int]:
        return {int(d) for d in self.work_days.split(",") if d}


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_departments_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # A short code (e.g. OPS) and the cost centre the accountant's journal splits salaries by.
    code: Mapped[str | None] = mapped_column(String(20))
    cost_centre: Mapped[str | None] = mapped_column(String(40))
    location: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)  # formatted text
    # The department above this one (Operations above Kitchen), and who leads it: the head decides for
    # everyone in it and in the departments below it, like a line manager.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    head_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL", use_alter=True,
                                                                name="fk_departments_head_id_employees"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Employee(Base):
    """A person on the payroll. Identity numbers and bank details are seen by owners and
    administrators only; staff see their own record."""

    __tablename__ = "employees"
    __table_args__ = (
        UniqueConstraint("org_id", "number", name="uq_employees_org_number"),
        UniqueConstraint("org_id", "national_id", name="uq_employees_org_national_id"),
        CheckConstraint("gender IS NULL OR gender IN ('female', 'male')", name="gender_known"),
        CheckConstraint("status IN ('active', 'left')", name="status_known"),
        CheckConstraint("w4_filing_status IS NULL OR w4_filing_status IN ('single', 'married', 'head')", name="w4_status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)  # EMP-0001
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    gender: Mapped[str | None] = mapped_column(String(6))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    national_id: Mapped[str | None] = mapped_column(String(16))
    rssb_number: Mapped[str | None] = mapped_column(String(20))
    tin: Mapped[str | None] = mapped_column(String(9))
    # A consultant registered with the tax office who files income tax declarations: paid in full, with no
    # withholding tax kept back (they pay their own). Unticked: the withholding tax is kept back and declared.
    declares_tax: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(254), index=True)  # links the employee to their Nezal sign-in
    address: Mapped[str | None] = mapped_column(String(200))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    job_title: Mapped[str | None] = mapped_column(String(80))
    manager_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), index=True)
    hire_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(6), default="active", index=True)
    left_on: Mapped[date | None] = mapped_column(Date)
    # A change of payment details waiting for a second person: {"bank_name", "bank_account", "momo_number"}.
    pending_payment: Mapped[dict | None] = mapped_column(JSONB)
    pending_payment_by: Mapped[str | None] = mapped_column(String(120))
    pending_payment_by_id: Mapped[str | None] = mapped_column(String(64))
    pending_payment_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Values of the company's own fields (CustomField), by field id.
    custom_fields: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    left_reason: Mapped[str | None] = mapped_column(String(200))
    # Profile picture: a small JPEG made from what was uploaded (location and camera details removed).
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    photo_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # When the identity of this former employee was erased (pay amounts are kept, without the person).
    anonymised_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    emergency_name: Mapped[str | None] = mapped_column(String(120))
    emergency_phone: Mapped[str | None] = mapped_column(String(32))
    bank_name: Mapped[str | None] = mapped_column(String(80))
    bank_account: Mapped[str | None] = mapped_column(String(40))
    momo_number: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(String(500))
    # Which payroll pays this person (Rwanda, USA...); empty = the business's first pay group.
    pay_group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pay_groups.id", ondelete="SET NULL"), index=True)
    # Paid for overtime (US: "non-exempt"). Managers in the US are often exempt.
    overtime_eligible: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # US Form W-4 (2020 or later). Amounts in cents: Step 3 credits and Step 4(a)/(b) a year, Step 4(c) a pay period.
    w4_filing_status: Mapped[str | None] = mapped_column(String(7))
    w4_step2: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    w4_credits: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    w4_other_income: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    w4_deductions: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    w4_extra: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    department: Mapped[Department | None] = relationship(foreign_keys=[department_id])
    pay_group: Mapped["PayGroup | None"] = relationship()
    manager: Mapped["Employee | None"] = relationship(remote_side="Employee.id")

    @property
    def code(self) -> str:
        return f"EMP-{self.number:04d}"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Contract(Base):
    """Terms of employment from a date. A new contract ends the one before it."""

    __tablename__ = "contracts"
    __table_args__ = (
        CheckConstraint("kind IN ('permanent', 'fixed_term', 'casual', 'internship', 'consultant')", name="kind_known"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="dates_in_order"),
        CheckConstraint("gross_salary >= 0", name="salary_not_negative"),
        CheckConstraint("hours_per_week > 0 AND hours_per_week <= 84", name="hours_range"),
        CheckConstraint("index_value IS NULL OR index_value > 0", name="index_value_positive"),
        CheckConstraint("pay_basis IN ('salary', 'hourly')", name="pay_basis_known"),
        CheckConstraint("pay_basis = 'salary' OR hourly_rate > 0", name="hourly_rate_set"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    job_title: Mapped[str | None] = mapped_column(String(80))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    probation_end: Mapped[date | None] = mapped_column(Date)
    # The position the contract is for: its salary components are paid on top of the salary.
    position_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("positions.id", ondelete="SET NULL"), index=True)
    # Amounts are in the smallest unit of the pay group's currency (RWF; US cents).
    pay_basis: Mapped[str] = mapped_column(String(6), default="salary", server_default="salary")
    gross_salary: Mapped[int] = mapped_column(Integer)  # salary: per month
    # True: this person's own agreed salary, paid as it is. False: follows the position's level salary.
    own_salary: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # This person's own index value (an exception): paid the position's index x this value instead of the company's
    # index value, and still follows when the index changes. Empty: the company's index value.
    index_value: Mapped[int | None] = mapped_column(Integer)
    hourly_rate: Mapped[int | None] = mapped_column(Integer)  # hourly: per hour
    hours_per_week: Mapped[int] = mapped_column(Integer, default=45)
    note: Mapped[str | None] = mapped_column(String(500))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LeaveType(Base):
    __tablename__ = "leave_types"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_leave_types_org_name"),
        CheckConstraint("days_per_year IS NULL OR days_per_year >= 0", name="days_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    # Working days a year; empty: no yearly balance (e.g. sick or maternity leave, decided case by case).
    days_per_year: Mapped[int | None] = mapped_column(Integer)
    is_annual: Mapped[bool] = mapped_column(Boolean, default=False)  # uses the business's annual leave days
    paid: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Holiday(Base):
    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("org_id", "day", name="uq_holidays_org_day"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(80))


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name="status_known"),
        CheckConstraint("end_date >= start_date", name="dates_in_order"),
        CheckConstraint("days >= 0", name="days_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    leave_type_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_types.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    days: Mapped[int] = mapped_column(Integer)  # working days, without public holidays
    reason: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(9), default="pending", index=True)
    requested_by_name: Mapped[str] = mapped_column(String(120))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    decided_by_name: Mapped[str | None] = mapped_column(String(120))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    decision_note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    employee: Mapped[Employee] = relationship()
    leave_type: Mapped[LeaveType] = relationship()


class Attendance(Base):
    """One employee's day, marked by hand (fingerprint devices come later)."""

    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("employee_id", "day", name="uq_attendance_employee_day"),
        CheckConstraint("status IN ('present', 'late', 'half_day', 'absent', 'off')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(8))
    check_in: Mapped[time | None] = mapped_column(Time)
    check_out: Mapped[time | None] = mapped_column(Time)
    note: Mapped[str | None] = mapped_column(String(200))
    user_name: Mapped[str] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Site(Base):
    """A place where people clock in at a gate: its location and radius, the secret its changing QR codes are signed
    with, and the private link the gate screen opens."""

    __tablename__ = "sites"
    __table_args__ = (
        CheckConstraint("radius_m BETWEEN 20 AND 2000", name="radius_range"),
        CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180", name="position_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    radius_m: Mapped[int] = mapped_column(Integer, default=150)
    secret: Mapped[str] = mapped_column(String(64))
    gate_token: Mapped[str] = mapped_column(String(64), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class GateScan(Base):
    """Every scan at a gate, accepted or not, and why: the record behind clocked times."""

    __tablename__ = "gate_scans"
    __table_args__ = (CheckConstraint("direction IN ('in', 'out')", name="direction_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    direction: Mapped[str] = mapped_column(String(3))
    accepted: Mapped[bool] = mapped_column(Boolean)
    reason: Mapped[str | None] = mapped_column(String(40))  # why it was refused
    distance_m: Mapped[int | None] = mapped_column(Integer)
    accuracy_m: Mapped[int | None] = mapped_column(Integer)


class Document(Base):
    """A file kept for an employee (signed contract, ID copy, certificate...). Only PDF, images and
    Office files are accepted, and they are always downloaded, never shown in the browser."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("kind IN ('contract', 'id', 'certificate', 'cv', 'other')", name="kind_known"),
        CheckConstraint("size > 0 AND size <= 5000000", name="size_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))
    filename: Mapped[str] = mapped_column(String(160))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    shared_with_employee: Mapped[bool] = mapped_column(Boolean, default=False)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Checklist(Base):
    """A reusable list of tasks for someone joining (onboarding) or leaving (offboarding)."""

    __tablename__ = "checklists"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_checklists_org_name"),
        CheckConstraint("kind IN ('onboarding', 'offboarding')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(12))
    # Starts by itself when someone is added (joining) or marked as having left (leaving).
    automatic: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    items: Mapped[list["ChecklistItem"]] = relationship(order_by="ChecklistItem.position", cascade="all, delete-orphan")


class ChecklistItem(Base):
    __tablename__ = "checklist_items"
    __table_args__ = (CheckConstraint("assignee IN ('hr', 'manager', 'employee')", name="assignee_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    checklist_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("checklists.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(160))
    assignee: Mapped[str] = mapped_column(String(8))
    # Due this many days after the start date (onboarding) or the last day (offboarding); may be negative.
    days: Mapped[int] = mapped_column(Integer, default=0)


class Task(Base):
    """Something to do for one employee: from a checklist, or added by hand."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("assignee IN ('hr', 'manager', 'employee')", name="assignee_known"),
        CheckConstraint("kind IN ('onboarding', 'offboarding', 'other')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(160))
    assignee: Mapped[str] = mapped_column(String(8))
    # The checklist it came from (a checklist is started once per person); empty for tasks added by hand.
    checklist_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("checklists.id", ondelete="SET NULL"), index=True)
    due_date: Mapped[date | None] = mapped_column(Date)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    done_by: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    employee: Mapped[Employee] = relationship()


class Job(Base):
    """A job opening. Open ones are listed on the business's public careers page."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'open', 'closed')", name="status_known"),
        CheckConstraint("kind IN ('permanent', 'fixed_term', 'casual', 'internship')", name="kind_known"),
        CheckConstraint("openings >= 1", name="openings_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    location: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))
    description: Mapped[str] = mapped_column(Text)  # formatted text (see richtext.py)
    openings: Mapped[int] = mapped_column(Integer, default=1)
    closes_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(6), default="draft", index=True)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    department: Mapped[Department | None] = relationship()


class Applicant(Base):
    __tablename__ = "applicants"
    __table_args__ = (
        CheckConstraint("stage IN ('new', 'screening', 'interview', 'offer', 'hired', 'rejected')", name="stage_known"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="rating_range"),
        CheckConstraint("source IN ('careers', 'manual')", name="source_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(32))
    message: Mapped[str | None] = mapped_column(String(3000))
    source: Mapped[str] = mapped_column(String(8))
    stage: Mapped[str] = mapped_column(String(10), default="new")
    rating: Mapped[int] = mapped_column(Integer, default=0)
    cv_filename: Mapped[str | None] = mapped_column(String(160))
    cv_content_type: Mapped[str | None] = mapped_column(String(100))
    cv_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    job: Mapped[Job] = relationship()

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class ApplicantNote(Base):
    """What the hiring team wrote about an applicant, and every stage change."""

    __tablename__ = "applicant_notes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    applicant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applicants.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(2000))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- performance ----------

class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (
        CheckConstraint("progress >= 0 AND progress <= 100", name="progress_range"),
        CheckConstraint("status IN ('open', 'done', 'dropped')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)  # formatted text
    due_date: Mapped[date | None] = mapped_column(Date)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(8), default="open")
    # A team or company goal this one helps reach.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("goals.id", ondelete="SET NULL"), index=True)
    # The manager's (or HR's) evaluation: 1-5 and a comment, given when the goal is done or at review time.
    rating: Mapped[int | None] = mapped_column(Integer)
    evaluation: Mapped[str | None] = mapped_column(String(2000))
    evaluated_by: Mapped[str | None] = mapped_column(String(120))
    evaluated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    employee: Mapped[Employee] = relationship()
    milestones: Mapped[list["GoalMilestone"]] = relationship(cascade="all, delete-orphan", order_by="GoalMilestone.position")
    comments: Mapped[list["GoalComment"]] = relationship(cascade="all, delete-orphan", order_by="GoalComment.created_at")


class GoalMilestone(Base):
    """A step towards a goal; when a goal has steps, its progress is the share of steps done."""

    __tablename__ = "goal_milestones"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("goals.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    done_on: Mapped[date | None] = mapped_column(Date)
    position: Mapped[int] = mapped_column(Integer, default=0)


class GoalComment(Base):
    __tablename__ = "goal_comments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("goals.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ReviewCycle(Base):
    """A round of performance reviews (e.g. 2026 mid-year) with its questions."""

    __tablename__ = "review_cycles"
    __table_args__ = (CheckConstraint("status IN ('open', 'closed')", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    questions: Mapped[list] = mapped_column(JSONB)
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(6), default="open")
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Review(Base):
    """One employee's review in a cycle: their own answers, then their manager's."""

    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("cycle_id", "employee_id", name="uq_reviews_cycle_employee"),
        CheckConstraint("self_rating IS NULL OR (self_rating >= 1 AND self_rating <= 5)", name="self_rating_range"),
        CheckConstraint("manager_rating IS NULL OR (manager_rating >= 1 AND manager_rating <= 5)", name="manager_rating_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    cycle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("review_cycles.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    self_answers: Mapped[list | None] = mapped_column(JSONB)
    self_rating: Mapped[int | None] = mapped_column(Integer)
    self_done_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    manager_answers: Mapped[list | None] = mapped_column(JSONB)
    manager_rating: Mapped[int | None] = mapped_column(Integer)
    manager_done_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    manager_name: Mapped[str | None] = mapped_column(String(120))

    cycle: Mapped[ReviewCycle] = relationship()
    employee: Mapped[Employee] = relationship()


# ---------- training ----------

class Course(Base):
    """A training: what it is about, who must take it and by when, its sessions, files and quiz."""

    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_courses_org_name"),
        CheckConstraint("valid_months IS NULL OR valid_months > 0", name="valid_months_positive"),
        CheckConstraint("audience IN ('none', 'everyone', 'new_joiners', 'selected')", name="audience_known"),
        CheckConstraint("pass_mark >= 0 AND pass_mark <= 100", name="pass_mark_range"),
        CheckConstraint("max_attempts >= 0", name="max_attempts_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)  # formatted text
    category: Mapped[str | None] = mapped_column(String(60))
    valid_months: Mapped[int | None] = mapped_column(Integer)  # e.g. first aid: 24; empty: never expires
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Who takes it: nobody automatically, everyone, people who join, or chosen departments and people.
    audience: Mapped[str] = mapped_column(String(11), default="none", server_default="none")
    department_ids: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    employee_ids: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    due_date: Mapped[date | None] = mapped_column(Date)  # everyone / chosen people finish by this day
    due_days: Mapped[int | None] = mapped_column(Integer)  # new joiners finish within this many days of joining
    pass_mark: Mapped[int] = mapped_column(Integer, default=70, server_default="70")  # % to pass the quiz
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")  # 0: no limit
    created_on: Mapped[date | None] = mapped_column(Date)

    sessions: Mapped[list["CourseSession"]] = relationship(cascade="all, delete-orphan", order_by="CourseSession.starts_at")
    materials: Mapped[list["CourseMaterial"]] = relationship(cascade="all, delete-orphan", order_by="CourseMaterial.position")
    questions: Mapped[list["QuizQuestion"]] = relationship(cascade="all, delete-orphan", order_by="QuizQuestion.position")


class CourseSession(Base):
    """When and where a training happens (in a room, or online)."""

    __tablename__ = "course_sessions"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="ends_after_start"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    location: Mapped[str | None] = mapped_column(String(160))
    online_link: Mapped[str | None] = mapped_column(String(500))
    trainer: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(String(500))


class CourseMaterial(Base):
    """A file (PDF, video, slides...) or a link people study for the training."""

    __tablename__ = "course_materials"
    __table_args__ = (
        CheckConstraint("kind IN ('file', 'link')", name="kind_known"),
        CheckConstraint("size >= 0 AND size <= 25000000", name="size_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(4))
    title: Mapped[str] = mapped_column(String(160))
    url: Mapped[str | None] = mapped_column(String(500))
    filename: Mapped[str | None] = mapped_column(String(160))
    content_type: Mapped[str | None] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Enrollment(Base):
    """A person who must (or chose to) take a training: due date, attendance, quiz result, completion."""

    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("course_id", "employee_id", name="uq_enrollments_course_employee"),
        CheckConstraint("source IN ('rule', 'manual')", name="source_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(6), default="rule")
    due_date: Mapped[date | None] = mapped_column(Date)
    attended: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_on: Mapped[date | None] = mapped_column(Date)
    best_score: Mapped[int | None] = mapped_column(Integer)  # % of the quiz
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    course: Mapped[Course] = relationship()
    employee: Mapped[Employee] = relationship()


class QuizQuestion(Base):
    """A question of a training's quiz: one right answer, or several (all must be ticked)."""

    __tablename__ = "quiz_questions"
    __table_args__ = (
        CheckConstraint("kind IN ('single', 'multiple')", name="kind_known"),
        CheckConstraint("points > 0", name="points_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(8), default="single")
    options: Mapped[list] = mapped_column(JSONB)
    correct: Mapped[list] = mapped_column(JSONB)  # positions of the right options
    points: Mapped[int] = mapped_column(Integer, default=1)
    position: Mapped[int] = mapped_column(Integer, default=0)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id", ondelete="CASCADE"), index=True)
    answers: Mapped[dict] = mapped_column(JSONB)  # question id -> chosen positions
    score: Mapped[int] = mapped_column(Integer)
    passed: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Training(Base):
    """A course an employee completed."""

    __tablename__ = "trainings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    completed_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(300))
    user_name: Mapped[str] = mapped_column(String(120))

    course: Mapped[Course] = relationship()
    employee: Mapped[Employee] = relationship()


# ---------- company assets ----------

class Asset(Base):
    """Something the business lends to staff: laptop, phone, motorbike, uniform..."""

    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint("status IN ('available', 'assigned', 'retired')", name="status_known"),
        CheckConstraint("value IS NULL OR value >= 0", name="value_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str | None] = mapped_column(String(60))
    serial: Mapped[str | None] = mapped_column(String(80))
    value: Mapped[int | None] = mapped_column(Integer)
    purchased_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(9), default="available", index=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), index=True)
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    employee: Mapped[Employee | None] = relationship()


class AssetEvent(Base):
    __tablename__ = "asset_events"
    __table_args__ = (CheckConstraint("kind IN ('assigned', 'returned', 'retired')", name="kind_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    employee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    on: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(300))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    employee: Mapped[Employee | None] = relationship()


# ---------- announcements and surveys ----------

class Announcement(Base):
    __tablename__ = "announcements"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)  # formatted text
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class Survey(Base):
    """A staff survey with its own questions (satisfaction, pulse, eNPS...). Answers are anonymous.

    questions: [{"id": "q1", "type": "scale|nps|yes_no|choice|multi|text", "text": "...",
                 "options": [...], "required": true}, ...] - fixed once the survey is open.
    """

    __tablename__ = "surveys"
    __table_args__ = (CheckConstraint("status IN ('draft', 'open', 'closed')", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)  # formatted text
    questions: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(6), default="draft")
    # Results by department (shown only for departments with enough answers to stay anonymous).
    by_department: Mapped[bool] = mapped_column(Boolean, default=False)
    closes_on: Mapped[date | None] = mapped_column(Date)
    opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SurveyResponse(Base):
    __tablename__ = "survey_responses"
    __table_args__ = (UniqueConstraint("survey_id", "voter", name="uq_survey_responses_survey_voter"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    survey_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"), index=True)
    # A one-way code (keyed with the server secret) so a person answers once, without saying who.
    voter: Mapped[str] = mapped_column(String(64))
    answers: Mapped[dict] = mapped_column(JSONB)
    # The department's name, only when the survey asks for results by department.
    department: Mapped[str | None] = mapped_column(String(80))
    # Only the day, not the time, so answers cannot be matched to who was online when.
    day: Mapped[date] = mapped_column(Date)


# ---------- payroll ----------

class PayrollRun(Base):
    """One month's pay for the whole business: a draft to check, then approved (locked), then paid."""

    __tablename__ = "payroll_runs"
    __table_args__ = (
        UniqueConstraint("pay_group_id", "period_start", name="uq_payroll_runs_pay_group_period_start"),
        CheckConstraint("status IN ('draft', 'approved', 'paid')", name="status_known"),
        CheckConstraint("period_end >= period_start", name="period_in_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    pay_group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_groups.id", ondelete="RESTRICT"), index=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)  # also the pay date used for the tax year
    status: Mapped[str] = mapped_column(String(8), default="draft")
    user_name: Mapped[str] = mapped_column(String(120))
    approved_by: Mapped[str | None] = mapped_column(String(120))
    prepared_by_id: Mapped[str | None] = mapped_column(String(64))  # who last worked it out (made or updated it); "system": made automatically
    # Approvals so far: [{"step", "user_id", "name", "at"}]; any change to the payroll starts them again.
    approvals: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    slips: Mapped[list["Payslip"]] = relationship(back_populates="run", cascade="all, delete-orphan",
                                                  order_by="Payslip.employee_name")
    pay_group: Mapped["PayGroup"] = relationship()


class Payslip(Base):
    """One employee's pay for the month. Amounts are whole RWF; the rates used are kept with it."""

    __tablename__ = "payslips"
    __table_args__ = (
        UniqueConstraint("run_id", "employee_id", name="uq_payslips_run_employee"),
        CheckConstraint("basic >= 0 AND transport >= 0 AND housing >= 0 AND other_allowances >= 0 "
                        "AND other_deductions >= 0", name="amounts_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payroll_runs.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="RESTRICT"), index=True)
    # Copied when the slip is made, so a payslip still reads right after the record changes.
    employee_name: Mapped[str] = mapped_column(String(170))
    employee_code: Mapped[str] = mapped_column(String(12))
    job_title: Mapped[str | None] = mapped_column(String(80))
    days_paid: Mapped[int] = mapped_column(Integer)
    days_in_month: Mapped[int] = mapped_column(Integer)
    contract_salary: Mapped[int] = mapped_column(Integer)
    basic: Mapped[int] = mapped_column(Integer)
    transport: Mapped[int] = mapped_column(Integer, default=0)
    housing: Mapped[int] = mapped_column(Integer, default=0)
    other_allowances: Mapped[int] = mapped_column(Integer, default=0)
    other_deductions: Mapped[int] = mapped_column(Integer, default=0)
    deduction_note: Mapped[str | None] = mapped_column(String(200))
    gross: Mapped[int] = mapped_column(Integer)
    paye: Mapped[int] = mapped_column(Integer)
    pension_ee: Mapped[int] = mapped_column(Integer)
    pension_er: Mapped[int] = mapped_column(Integer)
    maternity_ee: Mapped[int] = mapped_column(Integer)
    maternity_er: Mapped[int] = mapped_column(Integer)
    hazards_er: Mapped[int] = mapped_column(Integer)
    cbhi: Mapped[int] = mapped_column(Integer)
    net: Mapped[int] = mapped_column(Integer)
    employer_cost: Mapped[int] = mapped_column(Integer)
    # Hourly pay and overtime. Hours are kept in hundredths (7.5 h = 750).
    pay_basis: Mapped[str] = mapped_column(String(6), default="salary", server_default="salary")
    hourly_rate: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    regular_hours: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    overtime_hours: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    overtime_pay: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # The position and unit at the time (as on public-service payslips)
    position_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    position_name: Mapped[str | None] = mapped_column(String(80))
    level: Mapped[str | None] = mapped_column(String(20))
    grade_index: Mapped[int | None] = mapped_column(Integer)
    index_value: Mapped[int | None] = mapped_column(Integer)
    unit: Mapped[str | None] = mapped_column(String(80))
    # Every amount on the payslip, whatever the country: [{"code", "kind": earning|tax|deduction|employer, "amount", ...}]
    lines: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    taxes_ee: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    taxes_er: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rates: Mapped[dict] = mapped_column(JSONB)

    run: Mapped[PayrollRun] = relationship(back_populates="slips")
    employee: Mapped[Employee] = relationship()


class PayGroup(Base):
    """A payroll with its own country rules, currency and pay frequency (e.g. Rwanda monthly, USA biweekly)."""

    __tablename__ = "pay_groups"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_pay_groups_org_name"),
        CheckConstraint("country IN ('RW', 'US')", name="country_known"),
        CheckConstraint("frequency IN ('monthly', 'semimonthly', 'biweekly', 'weekly')", name="frequency_known"),
        CheckConstraint("weekly_hours > 0 AND weekly_hours <= 84", name="weekly_hours_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    country: Mapped[str] = mapped_column(String(2))
    currency: Mapped[str] = mapped_column(String(3))
    frequency: Mapped[str] = mapped_column(String(11), default="monthly")
    # Biweekly and weekly periods are counted from this date (the start of a pay period).
    anchor: Mapped[date | None] = mapped_column(Date)
    weekly_hours: Mapped[int] = mapped_column(Integer, default=40)
    overtime_multiplier: Mapped[str] = mapped_column(String(6), default="1.5")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Overtime(Base):
    """Overtime worked, recorded by hand: paid in the payroll of its period, or given back as time off."""

    __tablename__ = "overtime"
    __table_args__ = (
        CheckConstraint("hours > 0 AND hours <= 2400", name="hours_range"),
        CheckConstraint("compensation IN ('pay', 'time_off')", name="compensation_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    hours: Mapped[int] = mapped_column(Integer)  # hundredths of an hour
    compensation: Mapped[str] = mapped_column(String(8), default="pay")
    note: Mapped[str | None] = mapped_column(String(300))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    employee: Mapped[Employee] = relationship()


class PayItem(Base):
    """A charge of one pay group, worked out on every payslip: an allowance (earning), a deduction or an
    employer contribution. A fixed amount (in the group's smallest currency unit) or a share of pay."""

    __tablename__ = "pay_items"
    __table_args__ = (
        CheckConstraint("kind IN ('earning', 'deduction', 'employer')", name="kind_known"),
        CheckConstraint("method IN ('fixed', 'percent_basic', 'percent_gross')", name="method_known"),
        CheckConstraint("kind <> 'earning' OR method <> 'percent_gross'", name="earning_not_on_gross"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
        CheckConstraint("deduction_type IN ('contribution', 'withholding')", name="deduction_type_known"),
        CheckConstraint("applies_to IN ('everyone', 'assigned')", name="applies_to_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    pay_group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_groups.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(9))
    method: Mapped[str] = mapped_column(String(13))
    amount: Mapped[int] = mapped_column(Integer, default=0)  # fixed
    rate: Mapped[str] = mapped_column(String(10), default="0")  # share, e.g. "0.075"
    # Earnings: counted in tax and contribution bases. Deductions: taken before income tax (US 401(k)).
    taxable: Mapped[bool] = mapped_column(Boolean, default=True)
    pre_tax: Mapped[bool] = mapped_column(Boolean, default=False)
    # Earnings: counted in maternity and occupational hazards (False for transport).
    social_base: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # Deductions: a contribution (medical insurance: before CBHI) or a withholding (loan, advance: from net pay).
    deduction_type: Mapped[str] = mapped_column(String(12), default="withholding", server_default="withholding")
    # Everyone in the pay group, or only people whose position or recorded charges carry it.
    applies_to: Mapped[str] = mapped_column(String(8), default="everyone", server_default="everyone")
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Position(Base):
    """A job position in a unit (department): its level and the salary components that go with it.
    Basic pay = the level's index (from a salary scale kept by Nezal super admins) x the company's index value
    for that scale, or a set amount for positions not on a scale."""

    __tablename__ = "positions"
    __table_args__ = (UniqueConstraint("org_id", "name", "department_id", name="uq_positions_org_name_department"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    pay_group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_groups.id", ondelete="RESTRICT"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    # The platform's salary scale (its id there) and the level picked; level, index and index value are
    # copies, refreshed from the platform, so pay still works when it cannot be reached.
    scale_id: Mapped[str | None] = mapped_column(String(36))
    scale_name: Mapped[str | None] = mapped_column(String(120))
    level: Mapped[str | None] = mapped_column(String(20))
    index: Mapped[int | None] = mapped_column(Integer)
    index_value: Mapped[int | None] = mapped_column(Integer)
    scale_salary: Mapped[int | None] = mapped_column(Integer)  # index x the company's index value (a copy, kept)
    base_salary: Mapped[int] = mapped_column(Integer, default=0)  # positions not on a scale
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    department: Mapped[Department | None] = relationship()
    pay_group: Mapped["PayGroup"] = relationship()
    items: Mapped[list["PositionItem"]] = relationship(cascade="all, delete-orphan", order_by="PositionItem.created_at")

    @property
    def basic(self) -> int:
        if self.scale_id and self.scale_salary:
            return self.scale_salary  # index x the company's index value
        return self.base_salary


_ASK = object()


def monthly_salary(contract: "Contract", position: "Position | None" = _ASK) -> int:  # type: ignore[assignment]
    """What a salaried contract pays a month: the person's own agreed salary when it has one; otherwise, on a
    position on a scale, the index x the person's own index value (an exception) or the position's level salary
    (index x the company's index value), so it follows when the index or the value changes; otherwise the
    contract's. Contracts are history and never edited: the level salary is read here, as it is now."""
    if position is _ASK:
        from sqlalchemy.orm import object_session
        db = object_session(contract)
        position = db.get(Position, contract.position_id) if db is not None and contract.position_id else None
    if not contract.own_salary and position is not None and position.scale_id:
        if contract.index_value and position.index:
            return position.index * contract.index_value
        if position.basic:
            return position.basic
    return contract.gross_salary


class CompanyScale(Base):
    """A salary scale a company keeps for itself, beside the scales kept by Nezal: its levels and their index.
    Only this company sees it. It pays like the others: each level's index x the company's index value."""

    __tablename__ = "company_scales"
    __table_args__ = (UniqueConstraint("org_id", "country", "name", name="uq_company_scales_org_country_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    country: Mapped[str] = mapped_column(String(2))
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    levels: Mapped[list] = mapped_column(JSONB, default=list)  # [{"level": "7", "index": 2100}, ...] in order
    user_name: Mapped[str] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    def as_dict(self) -> dict:
        """The same shape as a Nezal scale, marked as the company's own."""
        return {"id": str(self.id), "country": self.country, "name": self.name, "is_active": self.is_active, "own": True,
                "levels": [{"level": str(lv["level"]), "index": int(lv["index"])} for lv in self.levels or []]}


class ScaleValue(Base):
    """What this company pays on a platform salary scale: its index value, the pay of one index point. A level
    pays its index x this value. (level_salaries: salaries typed per level before index values came back; read
    only for positions of a scale that has no index value yet.)"""

    __tablename__ = "scale_values"
    __table_args__ = (
        UniqueConstraint("org_id", "scale_id", name="uq_scale_values_org_scale"),
        CheckConstraint("index_value > 0", name="index_value_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    scale_id: Mapped[str] = mapped_column(String(36))
    index_value: Mapped[int | None] = mapped_column(Integer)  # in the scale country's smallest currency unit
    # Earlier: a monthly salary typed for each level, e.g. {"3.VI": 1600000}; the index value wins when set.
    level_salaries: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    user_name: Mapped[str] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    @staticmethod
    def of(db, org_id: uuid.UUID) -> dict[str, dict]:
        """This company's pay on each platform scale: {scale id: {"value": index value, "levels": {level: salary}}}."""
        from sqlalchemy import select
        return {v.scale_id: {"value": v.index_value, "levels": dict(v.level_salaries or {})}
                for v in db.scalars(select(ScaleValue).where(ScaleValue.org_id == org_id))}


class PositionItem(Base):
    """A salary component's value for one position (Housing 20% of basic, Transport 326,143...)."""

    __tablename__ = "position_items"
    __table_args__ = (
        UniqueConstraint("position_id", "item_id", name="uq_position_items_position_item"),
        CheckConstraint("method IN ('fixed', 'percent_basic', 'percent_gross')", name="method_known"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    position_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_items.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(13))
    amount: Mapped[int] = mapped_column(Integer, default=0)
    rate: Mapped[str] = mapped_column(String(10), default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    item: Mapped[PayItem] = relationship()


class EmployeeCharge(Base):
    """A bonus or a deduction recorded for one person before the pay run: one month, or each month
    from start to end (a loan repaid over months). The pay run of that month takes it."""

    __tablename__ = "employee_charges"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("EXTRACT(DAY FROM start_month) = 1 AND (end_month IS NULL OR EXTRACT(DAY FROM end_month) = 1)",
                        name="months_first_day"),
        CheckConstraint("end_month IS NULL OR end_month >= start_month", name="months_in_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_items.id", ondelete="RESTRICT"), index=True)
    start_month: Mapped[date] = mapped_column(Date, index=True)
    end_month: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[int] = mapped_column(Integer)  # in the pay group's smallest unit, each month
    note: Mapped[str | None] = mapped_column(String(200))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    employee: Mapped[Employee] = relationship()
    item: Mapped[PayItem] = relationship()



class Notification(Base):
    """What shows under the bell: the same notices as the emails (things to approve, decisions, reminders,
    announcements), kept even when the company turns emails off. For one person (their sign-in email, lower case),
    or for "role:hr": everyone who handles HR."""

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_notifications_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(160))
    recipient: Mapped[str] = mapped_column(String(254), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(500))
    link: Mapped[str] = mapped_column(String(300), default="/")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    # Read by: the person, or (for role:hr) the emails of those who opened it.
    read_by: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")


class EmailLog(Base):
    """An email sent (or not) to someone; its key stops the same reminder going out twice."""

    __tablename__ = "email_log"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(40))
    to: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class SignDocument(Base):
    """A document people must sign (a contract) or acknowledge (a policy), sent to one person or many."""

    __tablename__ = "sign_documents"
    __table_args__ = (
        CheckConstraint("kind IN ('sign', 'acknowledge')", name="kind_known"),
        CheckConstraint("status IN ('draft', 'open', 'closed')", name="status_known"),
        CheckConstraint("audience IN ('everyone', 'selected')", name="audience_known"),
        CheckConstraint("size >= 0 AND size <= 10000000", name="size_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    message: Mapped[str | None] = mapped_column(String(2000))
    kind: Mapped[str] = mapped_column(String(11), default="acknowledge")
    filename: Mapped[str | None] = mapped_column(String(160))
    content_type: Mapped[str | None] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    sha256: Mapped[str | None] = mapped_column(String(64))  # fingerprint of the file people sign
    audience: Mapped[str] = mapped_column(String(8), default="selected")
    department_ids: Mapped[list] = mapped_column(JSONB, default=list)
    employee_ids: Mapped[list] = mapped_column(JSONB, default=list)
    include_new: Mapped[bool] = mapped_column(Boolean, default=False)  # people who join later get it too
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(6), default="draft")
    sent_on: Mapped[date | None] = mapped_column(Date)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Signature(Base):
    """One person's signature (or acknowledgement) of a document, with what proves it: the name they typed,
    when, from where, and the fingerprint of the file they saw."""

    __tablename__ = "signatures"
    __table_args__ = (
        UniqueConstraint("document_id", "employee_id", name="uq_signatures_document_employee"),
        CheckConstraint("status IN ('pending', 'signed', 'declined')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sign_documents.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(8), default="pending")
    viewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    signed_name: Mapped[str | None] = mapped_column(String(160))
    signed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    sha256: Mapped[str | None] = mapped_column(String(64))
    decline_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    document: Mapped[SignDocument] = relationship()
    employee: Mapped[Employee] = relationship()


class PayChange(Base):
    """A raise, promotion or other pay change asked for someone, approved step by step, then applied as a new
    contract from its date (the contract before it ends the day before)."""

    __tablename__ = "pay_changes"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name="status_known"),
        CheckConstraint("reason IN ('merit', 'promotion', 'cost_of_living', 'market', 'correction', 'other')", name="reason_known"),
        CheckConstraint("new_salary >= 0", name="new_salary_not_negative"),
        CheckConstraint("new_index_value IS NULL OR new_index_value > 0", name="new_index_value_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(14), default="merit")
    effective_date: Mapped[date] = mapped_column(Date)
    pay_basis: Mapped[str] = mapped_column(String(6), default="salary")
    current_salary: Mapped[int] = mapped_column(Integer, default=0)  # monthly salary, or hourly rate
    new_salary: Mapped[int] = mapped_column(Integer)
    current_title: Mapped[str | None] = mapped_column(String(80))
    new_title: Mapped[str | None] = mapped_column(String(80))
    new_position_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("positions.id", ondelete="SET NULL"))
    # The person's own index value (an exception to the company's); new_salary is then the index x this value.
    current_index_value: Mapped[int | None] = mapped_column(Integer)
    new_index_value: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(1000))
    steps: Mapped[list] = mapped_column(JSONB)  # the approval steps, fixed when asked
    step: Mapped[int] = mapped_column(Integer, default=0)  # the step waiting now
    status: Mapped[str] = mapped_column(String(9), default="pending", index=True)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contracts.id", ondelete="SET NULL"))
    requested_by: Mapped[str] = mapped_column(String(120))
    requested_by_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    employee: Mapped[Employee] = relationship()
    decisions: Mapped[list["PayChangeStep"]] = relationship(cascade="all, delete-orphan", order_by="PayChangeStep.created_at")


class PayChangeStep(Base):
    """One approver's decision on a pay change."""

    __tablename__ = "pay_change_steps"
    __table_args__ = (CheckConstraint("decision IN ('approved', 'rejected')", name="decision_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    change_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_changes.id", ondelete="CASCADE"), index=True)
    step: Mapped[str] = mapped_column(String(16))  # department_head, hr, owner (manager: older changes)
    decision: Mapped[str] = mapped_column(String(8))
    note: Mapped[str | None] = mapped_column(String(500))
    user_name: Mapped[str] = mapped_column(String(120))
    user_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class FeedbackRequest(Base):
    """360 feedback: colleagues (managers, peers, people they lead) answer questions about one person."""

    __tablename__ = "feedback_requests"
    __table_args__ = (CheckConstraint("status IN ('open', 'closed')", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    questions: Mapped[list] = mapped_column(JSONB)
    with_rating: Mapped[bool] = mapped_column(Boolean, default=True)
    message: Mapped[str | None] = mapped_column(String(1000))
    due_date: Mapped[date | None] = mapped_column(Date)
    anonymous: Mapped[bool] = mapped_column(Boolean, default=True)
    share_with_subject: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(6), default="open")
    requested_by: Mapped[str] = mapped_column(String(120))
    requested_by_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    subject: Mapped[Employee] = relationship()
    givers: Mapped[list["FeedbackGiver"]] = relationship(cascade="all, delete-orphan", order_by="FeedbackGiver.created_at",
                                                          back_populates="request")


class FeedbackGiver(Base):
    __tablename__ = "feedback_givers"
    __table_args__ = (
        UniqueConstraint("request_id", "employee_id", name="uq_feedback_givers_request_employee"),
        CheckConstraint("relation IN ('manager', 'peer', 'report', 'self', 'other')", name="relation_known"),
        CheckConstraint("status IN ('pending', 'done', 'declined')", name="status_known"),
        CheckConstraint("rating IS NULL OR (rating >= 1 AND rating <= 5)", name="rating_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("feedback_requests.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    relation: Mapped[str] = mapped_column(String(7), default="peer")
    status: Mapped[str] = mapped_column(String(8), default="pending")
    answers: Mapped[list | None] = mapped_column(JSONB)
    rating: Mapped[int | None] = mapped_column(Integer)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    request: Mapped[FeedbackRequest] = relationship(back_populates="givers")
    employee: Mapped[Employee] = relationship()


class BenefitPlan(Base):
    """A benefit the company offers (health insurance, life cover, pension top-up, meals...), its monthly cost
    for the employee and the employer, and whether payroll takes it."""

    __tablename__ = "benefit_plans"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_benefit_plans_org_name"),
        CheckConstraint("kind IN ('health', 'life', 'pension', 'transport', 'meal', 'education', 'other')", name="kind_known"),
        CheckConstraint("employee_cost >= 0 AND employer_cost >= 0 AND dependant_cost >= 0", name="costs_not_negative"),
        CheckConstraint("deduction_type IN ('contribution', 'withholding')", name="deduction_type_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    pay_group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_groups.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(9), default="health")
    provider: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)  # formatted text
    # Monthly, in the pay group's smallest currency unit.
    employee_cost: Mapped[int] = mapped_column(Integer, default=0)
    employer_cost: Mapped[int] = mapped_column(Integer, default=0)
    dependant_cost: Mapped[int] = mapped_column(Integer, default=0)  # the employee pays this per dependant
    deduct_in_payroll: Mapped[bool] = mapped_column(Boolean, default=True)
    pre_tax: Mapped[bool] = mapped_column(Boolean, default=False)
    deduction_type: Mapped[str] = mapped_column(String(12), default="withholding")
    open_to_requests: Mapped[bool] = mapped_column(Boolean, default=True)  # staff may ask to join
    # Everyone whose contract is for one of these positions is in the plan, without being added one by one.
    position_ids: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    pay_group: Mapped["PayGroup"] = relationship()


class BenefitEnrollment(Base):
    """Someone in a benefit plan, from a date (and until one), with their dependants."""

    __tablename__ = "benefit_enrollments"
    __table_args__ = (
        CheckConstraint("status IN ('requested', 'active', 'ended', 'declined')", name="status_known"),
        CheckConstraint("dependants >= 0 AND dependants <= 20", name="dependants_range"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="dates_in_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benefit_plans.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(9), default="active")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    dependants: Mapped[int] = mapped_column(Integer, default=0)
    dependant_names: Mapped[str | None] = mapped_column(String(500))
    note: Mapped[str | None] = mapped_column(String(500))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    plan: Mapped[BenefitPlan] = relationship()
    employee: Mapped[Employee] = relationship()

    @property
    def employee_monthly(self) -> int:
        return self.plan.employee_cost + self.dependants * self.plan.dependant_cost


class CustomField(Base):
    """A field the company adds to employee records (e.g. T-shirt size, blood group, union member, next of kin)."""

    __tablename__ = "custom_fields"
    __table_args__ = (
        UniqueConstraint("org_id", "label", name="uq_custom_fields_org_label"),
        CheckConstraint("kind IN ('text', 'number', 'date', 'choice', 'yes_no')", name="kind_known"),
        CheckConstraint("section IN ('personal', 'job', 'emergency', 'other')", name="section_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(6), default="text")
    options: Mapped[list] = mapped_column(JSONB, default=list)  # for "choice"
    section: Mapped[str] = mapped_column(String(9), default="other")
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    visible_to_employee: Mapped[bool] = mapped_column(Boolean, default=True)
    editable_by_employee: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


HR_ROLES = ("admin", "payroll", "hr", "auditor", "department_head")


class HrSession(Base):
    """One person signed in to Nezal HR on one browser: when, from where, last seen; owners can end it."""

    __tablename__ = "hr_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)  # the Nezal account
    device: Mapped[str] = mapped_column(String(64))  # random id of the browser (a cookie)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ended_by: Mapped[str | None] = mapped_column(String(120))  # who signed them out; empty when they did
    role: Mapped[str | None] = mapped_column(String(10))  # their Nezal account role (owner, admin, member)


class HrRole(Base):
    """What a person may do in Nezal HR, beyond their own records:
    admin (everything), payroll (pay and payroll; reads people), hr (people, leave, hiring, growth; no salaries),
    auditor (reads everything, changes nothing), department_head (the people of their departments, like a line manager).
    Owners and administrators of the business are always admin."""

    __tablename__ = "hr_roles"
    __table_args__ = (
        UniqueConstraint("org_id", "email", name="uq_hr_roles_org_email"),
        CheckConstraint("role IN ('admin', 'payroll', 'hr', 'auditor', 'department_head')", name="role_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254))  # the person's Nezal sign-in, lower case
    role: Mapped[str] = mapped_column(String(15))
    department_ids: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ChangeLog(Base):
    """Who changed what on a record, when, from what to what."""

    __tablename__ = "change_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    entity: Mapped[str] = mapped_column(String(40))  # e.g. "employee", "contract"
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)  # the person it is about, if any
    action: Mapped[str] = mapped_column(String(8))  # created, changed, deleted
    changes: Mapped[dict] = mapped_column(JSONB, default=dict)  # field -> [old, new]
    label: Mapped[str | None] = mapped_column(String(200))
    user_name: Mapped[str] = mapped_column(String(120))
    user_email: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class AccessLog(Base):
    """Who looked at someone's sensitive data (pay, identity numbers, documents), and when."""

    __tablename__ = "access_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    what: Mapped[str] = mapped_column(String(40))
    user_name: Mapped[str] = mapped_column(String(120))
    user_email: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class ConsultantPayment(Base):
    """A payment for a consultant's services in a month: not payroll (no PAYE, no social security), but in Rwanda
    the withholding tax on service fees is kept back unless the consultant files their own tax declarations.
    Approved by the same steps as payroll; whoever made or changed it does not approve it."""

    __tablename__ = "consultant_payments"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'approved', 'paid')", name="status_known"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("withheld >= 0 AND withheld <= amount", name="withheld_in_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    month: Mapped[date] = mapped_column(Date, index=True)  # the first day of the month the service is paid for
    description: Mapped[str] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3))
    amount: Mapped[int] = mapped_column(Integer)  # the fee without VAT, in the smallest unit of the currency
    rate: Mapped[str] = mapped_column(String(10), default="0")  # the withholding tax rate used, e.g. "0.15"
    withheld: Mapped[int] = mapped_column(Integer, default=0)
    net: Mapped[int] = mapped_column(Integer)
    tin: Mapped[str | None] = mapped_column(String(9))  # as it was when the payment was worked out
    declares_tax: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(8), default="draft", index=True)
    approvals: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    prepared_by: Mapped[str] = mapped_column(String(120))
    prepared_by_id: Mapped[str] = mapped_column(String(64))
    sent_back: Mapped[str | None] = mapped_column(String(500))  # why it was sent back, until it is changed
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    paid_on: Mapped[date | None] = mapped_column(Date)

    employee: Mapped[Employee] = relationship()


class Timesheet(Base):
    """A week (Monday to Sunday) of hours for someone paid by the hour: each day's hours from their clock-in and
    clock-out (less the unpaid break), corrected by them with a note where needed, submitted, then approved by
    their manager or HR. Payroll pays approved hours; hours above the pay group's weekly hours are overtime."""

    __tablename__ = "timesheets"
    __table_args__ = (
        UniqueConstraint("employee_id", "week_start", name="uq_timesheets_employee_week"),
        CheckConstraint("status IN ('open', 'submitted', 'approved')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)  # a Monday
    status: Mapped[str] = mapped_column(String(9), default="open", index=True)
    # [{"day": "2026-11-16", "clock": 480 | None, "minutes": 480 | None, "note": str | None}]: minutes worked
    days: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    total_minutes: Mapped[int] = mapped_column(Integer, default=0)
    regular_minutes: Mapped[int] = mapped_column(Integer, default=0)
    overtime_minutes: Mapped[int] = mapped_column(Integer, default=0)
    weekly_limit: Mapped[int] = mapped_column(Integer, default=0)  # minutes, from the pay group when worked out
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approved_by: Mapped[str | None] = mapped_column(String(120))
    approved_by_id: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    sent_back: Mapped[str | None] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    employee: Mapped[Employee] = relationship()


class OutboxEvent(Base):
    """An event for the other Nezal applications, saved with the change it tells about; the events worker sends it.
    Not limited to one business (the worker sends every business's events), and never shown in the app."""

    __tablename__ = "outbox_events"
    __table_args__ = (Index("ix_outbox_events_unsent", "created_at", postgresql_where=sql_text("sent_at IS NULL")),)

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
