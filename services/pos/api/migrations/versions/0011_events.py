"""Events between Nezal applications: the outbox, the events already handled, people whose access was taken away,
and the cashier's email on each shift (to tell Nezal HR whose working day it was).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("shifts", sa.Column("user_email", sa.String(254), nullable=True))
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=True),
        sa.Column("payload", JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.Column("sent_at", TZ, nullable=True),
    )
    op.create_index("ix_outbox_events_unsent", "outbox_events", ["created_at"], postgresql_where=sa.text("sent_at IS NULL"))
    op.create_table(
        "processed_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("processed_at", TZ, nullable=False, server_default=sa.func.now()),
    )
    # Written by every business's requests and read by the events worker: no business filter on these two.
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON outbox_events, processed_events TO pos_app")
    op.create_table(
        "revoked_access",
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("revoked_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("org_id", "user_id", name="pk_revoked_access"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_revoked_access_org_id_businesses", ondelete="CASCADE"),
    )
    op.execute("ALTER TABLE revoked_access ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE revoked_access FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON revoked_access USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON revoked_access TO pos_app")


def downgrade() -> None:
    op.drop_table("revoked_access")
    op.drop_table("processed_events")
    op.drop_index("ix_outbox_events_unsent", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_column("shifts", "user_email")
