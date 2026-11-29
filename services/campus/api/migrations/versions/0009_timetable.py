"""Timetable: rooms and the weekly classes of each module in a teaching period.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TENANT = ("rooms", "class_slots")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _fk(table: str, column: str, target: str, ondelete: str = "CASCADE"):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "rooms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.PrimaryKeyConstraint("id", name="pk_rooms"),
        _fk("rooms", "org_id", "businesses"),
        sa.UniqueConstraint("org_id", "code", name="uq_rooms_org_code"),
        sa.CheckConstraint("capacity > 0", name="ck_rooms_capacity_positive"),
    )
    op.create_table(
        "class_slots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.Time(), nullable=False),
        sa.Column("ends_at", sa.Time(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=True),
        sa.Column("lecturer_email", sa.String(254), nullable=True),
        sa.Column("lecturer_name", sa.String(120), nullable=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_class_slots"),
        _fk("class_slots", "org_id", "businesses"),
        _fk("class_slots", "period_id", "periods"),
        _fk("class_slots", "module_id", "modules"),
        _fk("class_slots", "room_id", "rooms", "SET NULL"),
        sa.CheckConstraint("weekday BETWEEN 1 AND 7", name="ck_class_slots_weekday_known"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_class_slots_ends_after_start"),
        sa.CheckConstraint("kind IN ('lecture', 'tutorial', 'lab')", name="ck_class_slots_kind_known"),
    )
    op.create_index("ix_rooms_org_id", "rooms", ["org_id"])
    for column in ("org_id", "period_id", "module_id", "room_id", "lecturer_email"):
        op.create_index(f"ix_class_slots_{column}", "class_slots", [column])
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO campus_app")


def downgrade() -> None:
    op.drop_table("class_slots")
    op.drop_table("rooms")
