"""The shared calendar: events with guests, answers, a meeting (Nezal room or Meet/Zoom link) and reminders.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "calendar_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("organizer_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("starts_at", TZ, nullable=False),
        sa.Column("ends_at", TZ, nullable=False),
        sa.Column("meeting", sa.String(8), nullable=False),
        sa.Column("meeting_url", sa.String(500), nullable=True),
        sa.Column("room", sa.String(40), nullable=False),
        sa.Column("remind_minutes", sa.Integer(), nullable=False),
        sa.Column("cancelled_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_calendar_events"),
        sa.UniqueConstraint("room", name="uq_calendar_events_room"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"],
                                name="fk_calendar_events_organization_id_organizations", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organizer_id"], ["users.id"], name="fk_calendar_events_organizer_id_users",
                                ondelete="SET NULL"),
        sa.CheckConstraint("meeting IN ('none', 'nezal', 'link')", name="ck_calendar_events_meeting_known"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_calendar_events_ends_after_start"),
        sa.CheckConstraint("remind_minutes >= 0 AND remind_minutes <= 10080", name="ck_calendar_events_remind_range"),
    )
    op.create_index("ix_calendar_events_organization_id", "calendar_events", ["organization_id"])
    op.create_index("ix_calendar_events_starts_at", "calendar_events", ["starts_at"])
    op.create_table(
        "event_guests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("response", sa.String(8), nullable=False),
        sa.Column("responded_at", TZ, nullable=True),
        sa.Column("reminded_at", TZ, nullable=True),
        sa.Column("seen_at", TZ, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_event_guests"),
        sa.UniqueConstraint("event_id", "user_id", name="uq_event_guests_event_user"),
        sa.ForeignKeyConstraint(["event_id"], ["calendar_events.id"], name="fk_event_guests_event_id_calendar_events",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_event_guests_user_id_users", ondelete="CASCADE"),
        sa.CheckConstraint("response IN ('pending', 'yes', 'maybe', 'no')", name="ck_event_guests_response_known"),
    )
    op.create_index("ix_event_guests_event_id", "event_guests", ["event_id"])
    op.create_index("ix_event_guests_user_id", "event_guests", ["user_id"])


def downgrade() -> None:
    op.drop_table("event_guests")
    op.drop_table("calendar_events")
