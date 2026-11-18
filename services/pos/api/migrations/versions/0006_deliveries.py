"""Delivery tracking: riders, a delivery per sale with its status, and the history of each step.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("riders", "deliveries", "delivery_events")


def org(table: str) -> list:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.create_table(
        "riders",
        sa.Column("id", sa.Uuid(), nullable=False), *org("riders"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_riders"),
        sa.UniqueConstraint("org_id", "name", name="uq_riders_org_name"),
    )
    op.create_table(
        "deliveries",
        sa.Column("id", sa.Uuid(), nullable=False), *org("deliveries"),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("rider_id", sa.Uuid(), nullable=True),
        sa.Column("address", sa.String(200), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("out_at", TZ, nullable=True),
        sa.Column("done_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_deliveries"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], name="fk_deliveries_sale_id_sales", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_deliveries_branch_id_branches"),
        sa.ForeignKeyConstraint(["rider_id"], ["riders.id"], name="fk_deliveries_rider_id_riders"),
        sa.UniqueConstraint("sale_id", name="uq_deliveries_sale_id"),
        sa.CheckConstraint("status IN ('waiting', 'on_the_way', 'delivered', 'failed')", name="ck_deliveries_status_known"),
    )
    op.create_index("ix_deliveries_branch_id", "deliveries", ["branch_id"])
    op.create_index("ix_deliveries_status", "deliveries", ["status"])
    op.create_table(
        "delivery_events",
        sa.Column("id", sa.Uuid(), nullable=False), *org("delivery_events"),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("rider_name", sa.String(120), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_delivery_events"),
        sa.ForeignKeyConstraint(["delivery_id"], ["deliveries.id"], name="fk_delivery_events_delivery_id_deliveries",
                                ondelete="CASCADE"),
    )
    op.create_index("ix_delivery_events_delivery_id", "delivery_events", ["delivery_id"])

    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    op.execute("GRANT SELECT, INSERT, UPDATE ON riders, deliveries TO pos_app")
    op.execute("REVOKE ALL ON delivery_events FROM pos_app")
    op.execute("GRANT SELECT, INSERT ON delivery_events TO pos_app")


def downgrade() -> None:
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
