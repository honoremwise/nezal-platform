"""Documents to sign or acknowledge, and people's signatures with their proof.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _secure(table: str) -> None:
    op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def upgrade() -> None:
    op.create_table(
        "sign_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("message", sa.String(2000), nullable=True),
        sa.Column("kind", sa.String(11), nullable=False),
        sa.Column("filename", sa.String(160), nullable=True),
        sa.Column("content_type", sa.String(100), nullable=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("audience", sa.String(8), nullable=False),
        sa.Column("department_ids", JSONB(), nullable=False),
        sa.Column("employee_ids", JSONB(), nullable=False),
        sa.Column("include_new", sa.Boolean(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("sent_on", sa.Date(), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_sign_documents_org_id_businesses", ondelete="CASCADE"),
        sa.CheckConstraint("kind IN ('sign', 'acknowledge')", name="ck_sign_documents_kind_known"),
        sa.CheckConstraint("status IN ('draft', 'open', 'closed')", name="ck_sign_documents_status_known"),
        sa.CheckConstraint("audience IN ('everyone', 'selected')", name="ck_sign_documents_audience_known"),
        sa.CheckConstraint("size >= 0 AND size <= 10000000", name="ck_sign_documents_size_range"),
        sa.PrimaryKeyConstraint("id", name="pk_sign_documents"),
    )
    _secure("sign_documents")
    op.create_table(
        "signatures",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("viewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signed_name", sa.String(160), nullable=True),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(300), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("decline_reason", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_signatures_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["sign_documents.id"], name="fk_signatures_document_id_sign_documents", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_signatures_employee_id_employees", ondelete="CASCADE"),
        sa.UniqueConstraint("document_id", "employee_id", name="uq_signatures_document_employee"),
        sa.CheckConstraint("status IN ('pending', 'signed', 'declined')", name="ck_signatures_status_known"),
        sa.PrimaryKeyConstraint("id", name="pk_signatures"),
    )
    op.create_index("ix_signatures_document_id", "signatures", ["document_id"])
    op.create_index("ix_signatures_employee_id", "signatures", ["employee_id"])
    _secure("signatures")


def downgrade() -> None:
    for table in ("signatures", "sign_documents"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
