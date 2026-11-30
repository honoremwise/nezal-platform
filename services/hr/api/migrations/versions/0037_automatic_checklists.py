"""Checklists that start by themselves, and the checklist each task came from.

Revision ID: 0037
Revises: 0036
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("checklists", sa.Column("automatic", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("tasks", sa.Column("checklist_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_tasks_checklist_id_checklists", "tasks", "checklists", ["checklist_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_tasks_checklist_id", "tasks", ["checklist_id"])


def downgrade() -> None:
    op.drop_index("ix_tasks_checklist_id", table_name="tasks")
    op.drop_constraint("fk_tasks_checklist_id_checklists", "tasks", type_="foreignkey")
    op.drop_column("tasks", "checklist_id")
    op.drop_column("checklists", "automatic")
