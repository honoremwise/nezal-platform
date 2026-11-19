"""Salary scales move to the Nezal platform (kept by super admins); HR picks a level for each position.

The company's own grades are dropped. Positions that were on one keep their level and their pay as a set
basic amount until HR picks a level of a platform scale.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
TOUCHED = ("positions", "grades", "pay_groups")


def _owner_sees_all(on: bool) -> None:
    """Row-level security is forced even on the tables' owner; lift it while existing rows are copied."""
    for table in TOUCHED:
        op.execute(f"ALTER TABLE {table} {'NO FORCE' if on else 'FORCE'} ROW LEVEL SECURITY")


def upgrade() -> None:
    op.add_column("positions", sa.Column("scale_id", sa.String(36), nullable=True))
    op.add_column("positions", sa.Column("scale_name", sa.String(120), nullable=True))
    _owner_sees_all(True)
    op.execute("""
        UPDATE positions p SET level = g.level, base_salary = g.index * COALESCE(g.index_value, pg.index_value)
        FROM grades g JOIN pay_groups pg ON pg.id = g.pay_group_id
        WHERE p.grade_id = g.id AND COALESCE(g.index_value, pg.index_value) IS NOT NULL
    """)
    op.execute("""
        UPDATE positions SET base_salary = index * index_value
        WHERE grade_id IS NULL AND index IS NOT NULL AND index_value IS NOT NULL
    """)
    op.execute("UPDATE positions SET index = NULL, index_value = NULL")
    _owner_sees_all(False)
    op.drop_index("ix_positions_grade_id", "positions")
    op.drop_constraint("fk_positions_grade_id_grades", "positions", type_="foreignkey")
    op.drop_column("positions", "grade_id")
    op.execute("DROP POLICY IF EXISTS business_own ON grades")
    op.drop_table("grades")
    op.drop_column("pay_groups", "index_value")


def downgrade() -> None:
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
    op.drop_column("positions", "scale_name")
    op.drop_column("positions", "scale_id")
