"""Whoever makes something does not approve it: payroll approval steps (HR manager, then the CEO), automatic
monthly payroll, who decided each pay change step, and each sign-in's account role (to reach the CEO).

Revision ID: 0029
Revises: 0028
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("payroll_steps", JSONB(), nullable=False, server_default='["hr", "owner"]'))
    op.add_column("businesses", sa.Column("payroll_auto_day", sa.Integer(), nullable=True, server_default="25"))
    op.create_check_constraint("ck_businesses_payroll_auto_day_range", "businesses",
                               "payroll_auto_day IS NULL OR (payroll_auto_day >= 1 AND payroll_auto_day <= 28)")
    op.add_column("payroll_runs", sa.Column("approvals", JSONB(), nullable=False, server_default="[]"))
    op.add_column("pay_change_steps", sa.Column("user_id", sa.String(64), nullable=True))
    op.add_column("hr_sessions", sa.Column("role", sa.String(10), nullable=True))


def downgrade() -> None:
    op.drop_column("hr_sessions", "role")
    op.drop_column("pay_change_steps", "user_id")
    op.drop_column("payroll_runs", "approvals")
    op.drop_constraint("ck_businesses_payroll_auto_day_range", "businesses", type_="check")
    op.drop_column("businesses", "payroll_auto_day")
    op.drop_column("businesses", "payroll_steps")
