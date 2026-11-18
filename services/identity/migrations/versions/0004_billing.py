"""Billing: a payment due date per company, monthly invoices, and locking for unpaid invoices.

Existing trial and paid end dates move from each subscription to the company: the earliest one
becomes the company's payment due date, and the subscriptions become open-ended (billing now
decides access, with a grace period, instead of a hard end date per application).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("organizations", sa.Column("billing_due_at", TZ, nullable=True))
    op.add_column("organizations", sa.Column("locked_at", TZ, nullable=True))

    op.create_table(
        "invoices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("period_start", TZ, nullable=False),
        sa.Column("period_end", TZ, nullable=False),
        sa.Column("due_at", TZ, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("issued_at", TZ, nullable=False),
        sa.Column("overdue_notice_at", TZ, nullable=True),
        sa.Column("paid_at", TZ, nullable=True),
        sa.Column("paid_reference", sa.String(120), nullable=True),
        sa.Column("confirmed_by_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_invoices"),
        sa.UniqueConstraint("number", name="uq_invoices_number"),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], name="fk_invoices_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by_id"], ["users.id"], name="fk_invoices_confirmed_by_id_users", ondelete="SET NULL"
        ),
        sa.CheckConstraint("status IN ('open', 'paid', 'void')", name="ck_invoices_status_known"),
        sa.CheckConstraint("total >= 0", name="ck_invoices_total_not_negative"),
    )
    op.create_index("ix_invoices_organization_id", "invoices", ["organization_id"])

    op.create_table(
        "invoice_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("application_code", sa.String(30), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("users", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_invoice_lines"),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["invoices.id"], name="fk_invoice_lines_invoice_id_invoices", ondelete="CASCADE"
        ),
        sa.CheckConstraint("amount >= 0", name="ck_invoice_lines_amount_not_negative"),
    )
    op.create_index("ix_invoice_lines_invoice_id", "invoice_lines", ["invoice_id"])

    # Move end dates from subscriptions to the company.
    op.execute(
        """
        UPDATE organizations o SET billing_due_at = (
            SELECT min(s.ends_at) FROM subscriptions s
            WHERE s.organization_id = o.id AND s.status IN ('trial', 'active', 'past_due') AND s.ends_at IS NOT NULL
        )
        """
    )
    op.execute(
        """
        UPDATE subscriptions s SET ends_at = NULL
        FROM organizations o
        WHERE s.organization_id = o.id AND o.billing_due_at IS NOT NULL
          AND s.status IN ('trial', 'active', 'past_due')
        """
    )


def downgrade() -> None:
    # Give subscriptions back the company's due date as their end date.
    op.execute(
        """
        UPDATE subscriptions s SET ends_at = o.billing_due_at
        FROM organizations o
        WHERE s.organization_id = o.id AND o.billing_due_at IS NOT NULL AND s.ends_at IS NULL
          AND s.status IN ('trial', 'active', 'past_due')
        """
    )
    op.drop_index("ix_invoice_lines_invoice_id", table_name="invoice_lines")
    op.drop_table("invoice_lines")
    op.drop_index("ix_invoices_organization_id", table_name="invoices")
    op.drop_table("invoices")
    op.drop_column("organizations", "locked_at")
    op.drop_column("organizations", "billing_due_at")
