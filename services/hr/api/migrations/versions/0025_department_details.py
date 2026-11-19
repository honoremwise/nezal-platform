"""Departments: code, cost centre, location, description, the department above, and its head.

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("departments", sa.Column("code", sa.String(20), nullable=True))
    op.add_column("departments", sa.Column("cost_centre", sa.String(40), nullable=True))
    op.add_column("departments", sa.Column("location", sa.String(120), nullable=True))
    op.add_column("departments", sa.Column("description", sa.String(500), nullable=True))
    op.add_column("departments", sa.Column("parent_id", sa.Uuid(), nullable=True))
    op.add_column("departments", sa.Column("head_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_departments_parent_id_departments", "departments", "departments", ["parent_id"], ["id"],
                          ondelete="SET NULL")
    op.create_foreign_key("fk_departments_head_id_employees", "departments", "employees", ["head_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_departments_parent_id", "departments", ["parent_id"])
    op.create_index("ix_departments_head_id", "departments", ["head_id"])


def downgrade() -> None:
    op.drop_index("ix_departments_head_id", "departments")
    op.drop_index("ix_departments_parent_id", "departments")
    op.drop_constraint("fk_departments_head_id_employees", "departments", type_="foreignkey")
    op.drop_constraint("fk_departments_parent_id_departments", "departments", type_="foreignkey")
    for column in ("head_id", "parent_id", "description", "location", "cost_centre", "code"):
        op.drop_column("departments", column)
