"""360 feedback: requests about one person and the colleagues who answer.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0017"
down_revision = "0016"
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
        "feedback_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("questions", JSONB(), nullable=False),
        sa.Column("with_rating", sa.Boolean(), nullable=False),
        sa.Column("message", sa.String(1000), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("anonymous", sa.Boolean(), nullable=False),
        sa.Column("share_with_subject", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("requested_by", sa.String(120), nullable=False),
        sa.Column("requested_by_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_feedback_requests_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["employees.id"], name="fk_feedback_requests_subject_id_employees", ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_feedback_requests_status_known"),
        sa.PrimaryKeyConstraint("id", name="pk_feedback_requests"),
    )
    op.create_index("ix_feedback_requests_subject_id", "feedback_requests", ["subject_id"])
    _secure("feedback_requests")
    op.create_table(
        "feedback_givers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("relation", sa.String(7), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("answers", JSONB(), nullable=True),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_feedback_givers_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["request_id"], ["feedback_requests.id"], name="fk_feedback_givers_request_id_feedback_requests", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_feedback_givers_employee_id_employees", ondelete="CASCADE"),
        sa.UniqueConstraint("request_id", "employee_id", name="uq_feedback_givers_request_employee"),
        sa.CheckConstraint("relation IN ('manager', 'peer', 'report', 'self', 'other')", name="ck_feedback_givers_relation_known"),
        sa.CheckConstraint("status IN ('pending', 'done', 'declined')", name="ck_feedback_givers_status_known"),
        sa.CheckConstraint("rating IS NULL OR (rating >= 1 AND rating <= 5)", name="ck_feedback_givers_rating_range"),
        sa.PrimaryKeyConstraint("id", name="pk_feedback_givers"),
    )
    op.create_index("ix_feedback_givers_request_id", "feedback_givers", ["request_id"])
    op.create_index("ix_feedback_givers_employee_id", "feedback_givers", ["employee_id"])
    _secure("feedback_givers")


def downgrade() -> None:
    for table in ("feedback_givers", "feedback_requests"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
