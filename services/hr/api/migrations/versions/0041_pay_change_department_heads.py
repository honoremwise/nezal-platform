"""Pay changes: started by HR, approved by the head of the new position's department (moves) and the CEO.
Line managers no longer approve pay. The old default (line manager, HR) becomes the new one (department head,
CEO); elsewhere the line manager step becomes the department head step.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

ORDER = ("department_head", "hr", "owner")


def upgrade() -> None:
    op.alter_column("businesses", "pay_change_steps", server_default='["department_head", "owner"]')
    op.alter_column("pay_change_steps", "step", type_=sa.String(16), existing_type=sa.String(7), existing_nullable=False)
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, pay_change_steps FROM businesses")).fetchall()
    for org_id, steps in rows:
        steps = list(steps or [])
        if steps == ["manager", "hr"]:
            new = ["department_head", "owner"]
        else:
            chosen = {"department_head" if s == "manager" else s for s in steps}
            new = [s for s in ORDER if s in chosen] or ["department_head", "owner"]
        if new != steps:
            bind.execute(sa.text("UPDATE businesses SET pay_change_steps = CAST(:s AS jsonb) WHERE id = :id"),
                         {"s": __import__("json").dumps(new), "id": org_id})


def downgrade() -> None:
    op.alter_column("pay_change_steps", "step", type_=sa.String(7), existing_type=sa.String(16), existing_nullable=False)
    op.alter_column("businesses", "pay_change_steps", server_default='["manager", "hr"]')
