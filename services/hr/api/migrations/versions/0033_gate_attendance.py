"""Clocking in at the gate: sites with a location, radius and a changing QR code, and every scan.

Revision ID: 0033
Revises: 0032
Create Date: 2026-11-29
"""
import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
TZ = sa.DateTime(timezone=True)


def _protect(table: str, grants: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT {grants} ON {table} TO hr_app")


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("radius_m", sa.Integer(), nullable=False),
        sa.Column("secret", sa.String(64), nullable=False),
        sa.Column("gate_token", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.CheckConstraint("radius_m BETWEEN 20 AND 2000", name="ck_sites_radius_range"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180", name="ck_sites_position_valid"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_sites_org_id_businesses", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_sites"),
        sa.UniqueConstraint("gate_token", name="uq_sites_gate_token"),
    )
    op.create_index("ix_sites_org_id", "sites", ["org_id"])
    _protect("sites", "SELECT, INSERT, UPDATE")
    op.create_table(
        "gate_scans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=True),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("at", TZ, nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(40), nullable=True),
        sa.Column("distance_m", sa.Integer(), nullable=True),
        sa.Column("accuracy_m", sa.Integer(), nullable=True),
        sa.CheckConstraint("direction IN ('in', 'out')", name="ck_gate_scans_direction_known"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_gate_scans_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], name="fk_gate_scans_site_id_sites", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_gate_scans_employee_id_employees", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_gate_scans"),
    )
    for column in ("org_id", "site_id", "employee_id", "at"):
        op.create_index(f"ix_gate_scans_{column}", "gate_scans", [column])
    _protect("gate_scans", "SELECT, INSERT")  # the record of scans is never changed


def downgrade() -> None:
    op.drop_table("gate_scans")
    op.drop_table("sites")
