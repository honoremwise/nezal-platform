"""Salary scale: levels with their index for each pay group, one index value for the group (a level
may have its own), and positions linked to a level.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.add_column("pay_groups", sa.Column("index_value", sa.Integer(), nullable=True))
    op.create_table(
        "grades",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("pay_group_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("index_value", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_grades_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_group_id"], ["pay_groups.id"], name="fk_grades_pay_group_id_pay_groups", ondelete="CASCADE"),
        sa.UniqueConstraint("pay_group_id", "level", name="uq_grades_pay_group_level"),
        sa.CheckConstraint("index > 0", name="ck_grades_index_positive"),
        sa.PrimaryKeyConstraint("id", name="pk_grades"),
    )
    op.create_index("ix_grades_org_id", "grades", ["org_id"])
    op.create_index("ix_grades_pay_group_id", "grades", ["pay_group_id"])
    op.execute("ALTER TABLE grades ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE grades FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON grades USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.add_column("positions", sa.Column("grade_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_positions_grade_id_grades", "positions", "grades", ["grade_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_positions_grade_id", "positions", ["grade_id"])


def downgrade() -> None:
    op.drop_index("ix_positions_grade_id", "positions")
    op.drop_constraint("fk_positions_grade_id_grades", "positions", type_="foreignkey")
    op.drop_column("positions", "grade_id")
    op.execute("DROP POLICY IF EXISTS business_own ON grades")
    op.drop_table("grades")
    op.drop_column("pay_groups", "index_value")
