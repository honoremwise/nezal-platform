"""Calendar: events put by the applications (HR leave, Service Desk deadlines), all-day events, and each
company's time zone.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-29
"""
import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("timezone", sa.String(40), nullable=False, server_default="Africa/Kigali"))
    op.add_column("calendar_events", sa.Column("source", sa.String(12), nullable=True))
    op.add_column("calendar_events", sa.Column("source_key", sa.String(120), nullable=True))
    op.add_column("calendar_events", sa.Column("link", sa.String(500), nullable=True))
    op.add_column("calendar_events", sa.Column("all_day", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_unique_constraint("uq_calendar_events_source", "calendar_events", ["organization_id", "source", "source_key"])


def downgrade() -> None:
    op.drop_constraint("uq_calendar_events_source", "calendar_events", type_="unique")
    for column in ("all_day", "link", "source_key", "source"):
        op.drop_column("calendar_events", column)
    op.drop_column("organizations", "timezone")
