"""Nezal Tasks data: Kanban boards like Kanbanize. Every business's rows carry its Nezal organization id (org_id);
row-level security in PostgreSQL makes each request see only its own business's rows.

A business has workspaces (a team, a department, a programme). A workspace has boards. A board has a workflow
of columns, each in a stage (requested, in progress, done) and possibly split into sub-columns (In progress:
Doing, Review), with work-in-progress (WIP) limits; and swimlanes (rows: Standard, Expedite, a team or a
client). Cards sit in one leaf column and one lane. An initiatives board holds bigger pieces of work whose
children are cards on the team boards of the same workspace; their progress comes from those children.

Every move of a card is kept (card_events): that is what the history, cycle time and the cumulative flow
diagram are made from.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    Uuid,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

TENANT_TABLES = ("people", "workspaces", "boards", "board_members", "columns", "lanes", "cards", "card_events",
                 "comments", "attachments", "notices", "email_log", "objectives", "key_results", "checkins")
# How a piece of work (an initiative) or a key result is going. None on a key result: worked out from its progress.
HEALTH = ("on_track", "at_risk", "off_track", "on_hold")
STAGES = ("requested", "in_progress", "done")
BOARD_KINDS = ("team", "initiatives")
BOARD_ROLES = ("manager", "member", "observer")
PRIORITIES = ("low", "normal", "high", "critical")
WIP_POLICIES = ("warn", "block")
# A board's card types to start with (each board changes its own): key, name, colour.
DEFAULT_CARD_TYPES = [
    {"key": "task", "name": "Task", "color": "#257de0"},
    {"key": "bug", "name": "Bug", "color": "#e5484d"},
    {"key": "improvement", "name": "Improvement", "color": "#00a37a"},
    {"key": "request", "name": "Request", "color": "#f2a600"},
]
INITIATIVE_TYPES = [
    {"key": "initiative", "name": "Initiative", "color": "#7c5cdb"},
    {"key": "goal", "name": "Goal", "color": "#ee7fac"},
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Always stored and read back as a timezone-aware UTC time."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def _org() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)


class Business(Base):
    """This product's copy of a Nezal organization, refreshed at every sign-in."""

    __tablename__ = "businesses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # the Nezal organization id
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    emails_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    card_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # last card number given
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Person(Base):
    """Someone of the business who signed in to Tasks at least once: who can be added to boards and cards."""

    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("org_id", "email", name="uq_people_org_email"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    email: Mapped[str] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(160))
    # Off when their access to this application is taken away in the Nezal account: no longer offered.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    last_seen: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Board(Base):
    __tablename__ = "boards"
    __table_args__ = (
        CheckConstraint("kind IN ('team', 'initiatives')", name="kind_known"),
        CheckConstraint("wip_policy IN ('warn', 'block')", name="wip_policy_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(12), default="team")
    # [{"key": "task", "name": "Task", "color": "#257de0"}, ...]
    card_types: Mapped[list] = mapped_column(JSONB, default=list)
    # warn: a full column turns red but takes the card; block: a full column refuses it.
    wip_policy: Mapped[str] = mapped_column(String(8), default="warn")
    # Open boards: every staff member of the business works on them. Private: only the people listed as members.
    is_private: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class BoardMember(Base):
    """Who works on a board: managers set its workflow and members; members add and move cards; observers read."""

    __tablename__ = "board_members"
    __table_args__ = (
        UniqueConstraint("board_id", "email", name="uq_board_members_board_email"),
        CheckConstraint("role IN ('manager', 'member', 'observer')", name="role_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(10), default="member")


class Column(Base):
    """A workflow column. A column with sub-columns holds no cards itself; its WIP limit counts its sub-columns'."""

    __tablename__ = "columns"
    __table_args__ = (CheckConstraint("stage IN ('requested', 'in_progress', 'done')", name="stage_known"),
                      CheckConstraint("wip_limit IS NULL OR wip_limit > 0", name="wip_positive"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("columns.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(60))
    stage: Mapped[str] = mapped_column(String(12))
    position: Mapped[int] = mapped_column(Integer, default=0)
    wip_limit: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(String(300))  # the column's "definition of done"


class Lane(Base):
    """A swimlane: a row across the board (Standard, Expedite, a team, a client)."""

    __tablename__ = "lanes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    color: Mapped[str] = mapped_column(String(7), default="#8a94a6")
    position: Mapped[int] = mapped_column(Integer, default=0)
    wip_limit: Mapped[int | None] = mapped_column(Integer)


class Card(Base):
    __tablename__ = "cards"
    __table_args__ = (
        UniqueConstraint("org_id", "number", name="uq_cards_org_number"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'critical')", name="priority_known"),
        Index("ix_cards_board_place", "board_id", "column_id", "lane_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    number: Mapped[int] = mapped_column(Integer)  # shown as #123, one series per business
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"), index=True)
    column_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("columns.id"))
    lane_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("lanes.id"))
    position: Mapped[float] = mapped_column(Float, default=0)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)  # formatted text (HTML, cleaned)
    type_key: Mapped[str] = mapped_column(String(30), default="task")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    assignees: Mapped[list] = mapped_column(JSONB, default=list)  # emails
    owner_email: Mapped[str | None] = mapped_column(String(254))  # who is accountable
    tags: Mapped[list] = mapped_column(JSONB, default=list)
    size: Mapped[int | None] = mapped_column(Integer)  # estimate: points or hours, as the team counts
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    blocked_reason: Mapped[str | None] = mapped_column(String(300))  # set: the card is blocked
    checklist: Mapped[list] = mapped_column(JSONB, default=list)  # [{"id", "text", "done"}]
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cards.id", ondelete="SET NULL"), index=True)
    created_by: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    column_since: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)  # in this column since
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # first entered an in-progress column
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # entered a done column (cleared if it goes back)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # Initiatives: on_track, at_risk, off_track, on_hold (set by their owner; shown on the portfolio).
    health: Mapped[str | None] = mapped_column(String(10))
    key_result_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("key_results.id", ondelete="SET NULL"))


class CardEvent(Base):
    """What happened to a card: made, moved, assigned, blocked, edited, archived. Moves carry both columns."""

    __tablename__ = "card_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    card_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    from_column_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    to_column_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    by_name: Mapped[str] = mapped_column(String(160))
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    card_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    author_email: Mapped[str] = mapped_column(String(254))
    author_name: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)  # formatted text (HTML, cleaned)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Attachment(Base):
    """A file on a card. Uploaded first (with a claim only the uploader's browser holds), then joined to the card."""

    __tablename__ = "attachments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    card_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    claim: Mapped[str] = mapped_column(String(43))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by: Mapped[str] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Notice(Base):
    """A bell notice for one person (by email): a card given to them, a mention, a comment on their card."""

    __tablename__ = "notices"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_notices_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    email: Mapped[str] = mapped_column(String(254), index=True)
    card_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class EmailLog(Base):
    """Every email sent, by key: the same key never goes out twice."""

    __tablename__ = "email_log"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(40))
    to: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Objective(Base):
    """An OKR objective of a workspace for a period ("Grow sales in the North", 2026 Q1). Its progress is the
    average of its key results' progress."""

    __tablename__ = "objectives"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(1000))
    owner_email: Mapped[str | None] = mapped_column(String(254))
    period: Mapped[str] = mapped_column(String(30))  # e.g. "2026 Q1"
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class KeyResult(Base):
    """A measurable result of an objective: from a start value to a target ("Monthly sales 40M -> 60M RWF").
    A KPI is a key result that is followed over time (check-ins); progress = (current - start) / (target - start)."""

    __tablename__ = "key_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    objective_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("objectives.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str | None] = mapped_column(String(20))  # %, RWF, customers...
    start_value: Mapped[float] = mapped_column(Float, default=0)
    target_value: Mapped[float] = mapped_column(Float)
    current_value: Mapped[float] = mapped_column(Float, default=0)
    owner_email: Mapped[str | None] = mapped_column(String(254))
    health: Mapped[str | None] = mapped_column(String(10))  # set by hand; empty: worked out
    position: Mapped[int] = mapped_column(Integer, default=0)


class Checkin(Base):
    """A key result's value on a day, with a note: the trend line of the KPI."""

    __tablename__ = "checkins"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = _org()
    key_result_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("key_results.id", ondelete="CASCADE"), index=True)
    value: Mapped[float] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(String(500))
    by_name: Mapped[str] = mapped_column(String(160))
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
from sqlalchemy import Index as _Index  # noqa: E402
from sqlalchemy import text as _sql_text  # noqa: E402


class OutboxEvent(Base):
    """An event for the other Nezal applications, saved with the change it tells about; the events worker sends it.
    Not limited to one business (the worker sends every business's events), and never shown in the app."""

    __tablename__ = "outbox_events"
    __table_args__ = (_Index("ix_outbox_events_unsent", "created_at", postgresql_where=_sql_text("sent_at IS NULL")),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(60))
    org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ProcessedEvent(Base):
    """An event from another application that was handled: one that arrives again is ignored."""

    __tablename__ = "processed_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(60))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
