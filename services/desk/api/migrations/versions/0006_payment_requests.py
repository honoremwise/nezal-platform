"""Payment requests: the company's suppliers and beneficiaries, its funding accounts (where money is paid from),
a "changes" status (an approver asked the requester to change the request), and a starter "Payment request"
form on the Finance and travel desks that do not have one yet.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"

PAYMENT_FIELDS = [
    {"key": "payment_kind", "label": "Kind of payment", "kind": "select", "required": True, "help": None,
     "options": ["Reimbursement (pay me back)", "Paying someone"]},
    {"key": "source_of_funds", "label": "Source of funds", "kind": "account", "required": True,
     "help": "The account the money is paid from."},
    {"key": "motif", "label": "Motif", "kind": "textarea", "required": True, "help": "What the payment is for, and why."},
    {"key": "payee", "label": "Beneficiary or supplier", "kind": "supplier", "required": True,
     "help": "Choose from the company's list, or type a name. For a reimbursement, choose or type yourself."},
    {"key": "destination", "label": "Destination (bank account or MoMo)", "kind": "text", "required": True,
     "help": "Filled from the beneficiary or supplier you choose; change it if they are paid elsewhere."},
    {"key": "amounts", "label": "Amounts", "kind": "items", "required": True, "currency": "RWF",
     "help": "One line per thing paid; the total is worked out for you."},
    {"key": "documents", "label": "Invoice, receipts or quotation", "kind": "file", "required": False,
     "help": "The supplier's invoice, your receipts or a quotation."},
]


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def upgrade() -> None:
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("suppliers"),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(11), nullable=False),
        sa.Column("bank_name", sa.String(120), nullable=True),
        sa.Column("account_number", sa.String(60), nullable=True),
        sa.Column("momo_number", sa.String(20), nullable=True),
        sa.Column("tin", sa.String(30), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_suppliers"),
        sa.UniqueConstraint("org_id", "name", name="uq_suppliers_org_name"),
        sa.CheckConstraint("kind IN ('supplier', 'beneficiary')", name="ck_suppliers_kind_known"),
    )
    op.create_index("ix_suppliers_org_id", "suppliers", ["org_id"])
    op.create_table(
        "funding_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("funding_accounts"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("number", sa.String(60), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_funding_accounts"),
        sa.UniqueConstraint("org_id", "name", name="uq_funding_accounts_org_name"),
    )
    op.create_index("ix_funding_accounts_org_id", "funding_accounts", ["org_id"])
    for table in ("suppliers", "funding_accounts"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO desk_app")

    op.drop_constraint("ck_tickets_status_known", "tickets", type_="check")
    op.create_check_constraint(
        "ck_tickets_status_known", "tickets",
        "status IN ('approval', 'changes', 'new', 'open', 'waiting', 'resolved', 'closed', 'declined')")

    bind = op.get_bind()
    desks = bind.execute(sa.text("SELECT id, org_id FROM desks WHERE name = 'Finance and travel'")).fetchall()
    for desk_id, org_id in desks:
        if bind.scalar(sa.text("SELECT 1 FROM request_types WHERE desk_id = :d AND name = 'Payment request'"), {"d": desk_id}):
            continue
        category = bind.scalar(sa.text("SELECT id FROM categories WHERE desk_id = :d AND name = 'Expenses'"), {"d": desk_id})
        position = bind.scalar(sa.text("SELECT COALESCE(MAX(position), -1) + 1 FROM request_types WHERE desk_id = :d"), {"d": desk_id})
        bind.execute(sa.text(
            "INSERT INTO request_types (id, org_id, desk_id, name, description, category_id, priority, fields, approvers, "
            "is_active, position, created_at) VALUES (:id, :org, :desk, 'Payment request', :description, :category, 'normal', "
            "CAST(:fields AS jsonb), '[]'::jsonb, true, :position, now())"),
            {"id": uuid.uuid4(), "org": org_id, "desk": desk_id, "category": category, "position": position,
             "description": "A reimbursement, or paying a supplier or a beneficiary.", "fields": json.dumps(PAYMENT_FIELDS)})


def downgrade() -> None:
    op.execute("UPDATE tickets SET status = 'approval' WHERE status = 'changes'")
    op.drop_constraint("ck_tickets_status_known", "tickets", type_="check")
    op.create_check_constraint(
        "ck_tickets_status_known", "tickets",
        "status IN ('approval', 'new', 'open', 'waiting', 'resolved', 'closed', 'declined')")
    op.drop_table("funding_accounts")
    op.drop_table("suppliers")
