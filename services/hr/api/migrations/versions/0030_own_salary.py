"""A contract can pay its own salary, above or below its position's level salary (agreed when hiring, or by an
approved pay change). Contracts without one keep following the level salary.

The index value is no longer used: a level is paid the salary the company sets for it. Positions that were paid
index x index value keep that amount as their level salary, so nobody's pay changes.

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contracts", sa.Column("own_salary", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("ALTER TABLE positions NO FORCE ROW LEVEL SECURITY")  # the owner must see every row here
    op.execute("UPDATE positions SET scale_salary = index * index_value WHERE scale_id IS NOT NULL "
               "AND scale_salary IS NULL AND index IS NOT NULL AND index_value IS NOT NULL")
    op.execute("UPDATE positions SET index_value = NULL")
    # Contracts on a level were paid the level salary whatever they said: record that amount on them, so every
    # screen shows what payroll pays (nobody's pay changes).
    op.execute("ALTER TABLE contracts NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE contracts c SET gross_salary = p.scale_salary FROM positions p WHERE c.position_id = p.id "
               "AND p.scale_id IS NOT NULL AND p.scale_salary IS NOT NULL AND c.pay_basis = 'salary' "
               "AND (c.end_date IS NULL OR c.end_date >= CURRENT_DATE)")
    op.execute("ALTER TABLE contracts FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE positions FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_column("contracts", "own_salary")
