"""Fees (structures, invoices, payments, scholarships and charges) and registration for teaching periods.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
MONEY = sa.Numeric(14, 2)
TENANT = ("fee_structures", "invoices", "payments", "adjustments", "registrations")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def _id(table: str) -> list:
    return [sa.Column("id", sa.Uuid(), nullable=False), sa.PrimaryKeyConstraint("id", name=f"pk_{table}")]


def _fk(table: str, column: str, target: str, ondelete: str):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    op.add_column("businesses", sa.Column("currency", sa.String(3), nullable=False, server_default="RWF"))
    op.add_column("businesses", sa.Column("clearance_percent", sa.Integer(), nullable=False, server_default="50"))
    op.add_column("businesses", sa.Column("invoice_seq", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("businesses", sa.Column("receipt_seq", sa.Integer(), nullable=False, server_default="0"))

    op.create_table(
        "fee_structures", *_id("fee_structures"), *_org("fee_structures"),
        sa.Column("year_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("programme_id", sa.Uuid(), nullable=True),
        sa.Column("study_year", sa.Integer(), nullable=True),
        sa.Column("lines", JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _fk("fee_structures", "year_id", "academic_years", "RESTRICT"),
        _fk("fee_structures", "programme_id", "programmes", "RESTRICT"),
        sa.UniqueConstraint("org_id", "year_id", "name", name="uq_fee_structures_org_year_name"),
        sa.CheckConstraint("study_year IS NULL OR study_year BETWEEN 1 AND 10", name="ck_fee_structures_study_year_range"),
    )
    op.create_table(
        "invoices", *_id("invoices"), *_org("invoices"),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("year_id", sa.Uuid(), nullable=False),
        sa.Column("structure_id", sa.Uuid(), nullable=True),
        sa.Column("lines", JSONB(), nullable=False),
        sa.Column("total", MONEY, nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("invoices", "student_id", "students", "RESTRICT"),
        _fk("invoices", "year_id", "academic_years", "RESTRICT"),
        _fk("invoices", "structure_id", "fee_structures", "SET NULL"),
        sa.UniqueConstraint("org_id", "number", name="uq_invoices_org_number"),
        sa.UniqueConstraint("student_id", "structure_id", name="uq_invoices_student_structure"),
        sa.CheckConstraint("status IN ('issued', 'cancelled')", name="ck_invoices_status_known"),
    )
    op.create_table(
        "payments", *_id("payments"), *_org("payments"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("year_id", sa.Uuid(), nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("method", sa.String(14), nullable=False),
        sa.Column("reference", sa.String(80), nullable=True),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("slip_name", sa.String(200), nullable=True),
        sa.Column("slip_type", sa.String(100), nullable=True),
        sa.Column("slip_data", sa.LargeBinary(), nullable=True),
        sa.Column("receipt_number", sa.String(20), nullable=True),
        sa.Column("recorded_by", sa.String(120), nullable=False),
        sa.Column("confirmed_by", sa.String(120), nullable=True),
        sa.Column("confirmed_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        _fk("payments", "student_id", "students", "RESTRICT"),
        _fk("payments", "year_id", "academic_years", "RESTRICT"),
        sa.UniqueConstraint("org_id", "receipt_number", name="uq_payments_org_receipt_number"),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
        sa.CheckConstraint("status IN ('pending', 'confirmed', 'rejected')", name="ck_payments_status_known"),
        sa.CheckConstraint("method IN ('bank_slip', 'mobile_money', 'bank_transfer', 'cash', 'other')",
                           name="ck_payments_method_known"),
    )
    op.create_table(
        "adjustments", *_id("adjustments"), *_org("adjustments"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("year_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("adjustments", "student_id", "students", "RESTRICT"),
        _fk("adjustments", "year_id", "academic_years", "RESTRICT"),
        sa.CheckConstraint("amount > 0", name="ck_adjustments_amount_positive"),
        sa.CheckConstraint("kind IN ('scholarship', 'discount', 'waiver', 'charge')", name="ck_adjustments_kind_known"),
    )
    op.create_table(
        "registrations", *_id("registrations"), *_org("registrations"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("programme_id", sa.Uuid(), nullable=False),
        sa.Column("study_year", sa.Integer(), nullable=False),
        sa.Column("modules", JSONB(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("cleared", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("override_reason", sa.String(300), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _fk("registrations", "student_id", "students", "CASCADE"),
        _fk("registrations", "period_id", "periods", "RESTRICT"),
        _fk("registrations", "programme_id", "programmes", "RESTRICT"),
        sa.UniqueConstraint("student_id", "period_id", name="uq_registrations_student_period"),
        sa.CheckConstraint("status IN ('registered', 'cancelled')", name="ck_registrations_status_known"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("fee_structures", "year_id"), ("invoices", "student_id"), ("invoices", "year_id"),
                          ("payments", "student_id"), ("payments", "year_id"), ("payments", "reference"),
                          ("payments", "status"), ("adjustments", "student_id"), ("adjustments", "year_id"),
                          ("registrations", "student_id"), ("registrations", "period_id")):
        op.create_index(f"ix_{table}_{column}", table, [column])

    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO campus_app")


def downgrade() -> None:
    for table in ("registrations", "adjustments", "payments", "invoices", "fee_structures"):
        op.drop_table(table)
    for column in ("receipt_seq", "invoice_seq", "clearance_percent", "currency"):
        op.drop_column("businesses", column)
