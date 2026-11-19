"""The demo salary scale was first seeded as "Demo scale (not official)", which confused people: call it
"Salary scale" (unless a scale of that name already exists in the same country).

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-19
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE salary_scales s SET name = 'Salary scale'
        WHERE s.name = 'Demo scale (not official)'
          AND NOT EXISTS (SELECT 1 FROM salary_scales o WHERE o.country = s.country AND o.name = 'Salary scale')
    """)


def downgrade() -> None:
    pass  # only a name
