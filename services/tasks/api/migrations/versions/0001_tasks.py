"""Nezal Tasks: workspaces, boards with their workflow (columns, sub-columns, WIP limits, swimlanes), cards and
their history, comments, files, OKRs (objectives, key results, check-ins), notices and the email log, with
row-level security.

The app works as the tasks_app role (a role without login that the connecting user switches to). Row-level
security lets tasks_app see and change only the rows of the business named in the transaction setting app.org_id.

Revision ID: 0001
Revises:
Create Date: 2026-12-02
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("people", "workspaces", "boards", "board_members", "columns", "lanes", "cards", "card_events", "comments",
          "attachments", "notices", "email_log", "objectives", "key_results", "checkins")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), nullable=False)


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def _fk(table: str, column: str, target: str, ondelete: str | None = "CASCADE") -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def _pk(table: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint("id", name=f"pk_{table}")


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tasks_app') THEN
                CREATE ROLE tasks_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    op.execute("GRANT tasks_app TO CURRENT_USER")

    op.create_table(
        "businesses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("emails_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("card_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _pk("businesses"),
        sa.UniqueConstraint("slug", name="uq_businesses_slug"),
    )
    op.create_table(
        "people", _id(), *_org("people"),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("last_seen", TZ, nullable=False),
        _pk("people"),
        sa.UniqueConstraint("org_id", "email", name="uq_people_org_email"),
    )
    op.create_table(
        "workspaces", _id(), *_org("workspaces"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _pk("workspaces"),
    )
    op.create_table(
        "objectives", _id(), *_org("objectives"),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("owner_email", sa.String(254), nullable=True),
        sa.Column("period", sa.String(30), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("objectives", "workspace_id", "workspaces"),
        _pk("objectives"),
    )
    op.create_table(
        "key_results", _id(), *_org("key_results"),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(20), nullable=True),
        sa.Column("start_value", sa.Float(), nullable=False),
        sa.Column("target_value", sa.Float(), nullable=False),
        sa.Column("current_value", sa.Float(), nullable=False),
        sa.Column("owner_email", sa.String(254), nullable=True),
        sa.Column("health", sa.String(10), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        _fk("key_results", "objective_id", "objectives"),
        _pk("key_results"),
    )
    op.create_table(
        "checkins", _id(), *_org("checkins"),
        sa.Column("key_result_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("by_name", sa.String(160), nullable=False),
        sa.Column("at", TZ, nullable=False),
        _fk("checkins", "key_result_id", "key_results"),
        _pk("checkins"),
    )
    op.create_table(
        "boards", _id(), *_org("boards"),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("card_types", JSONB(), nullable=False),
        sa.Column("wip_policy", sa.String(8), nullable=False),
        sa.Column("is_private", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.CheckConstraint("kind IN ('team', 'initiatives')", name="ck_boards_kind_known"),
        sa.CheckConstraint("wip_policy IN ('warn', 'block')", name="ck_boards_wip_policy_known"),
        _fk("boards", "workspace_id", "workspaces"),
        _pk("boards"),
    )
    op.create_table(
        "board_members", _id(), *_org("board_members"),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.CheckConstraint("role IN ('manager', 'member', 'observer')", name="ck_board_members_role_known"),
        _fk("board_members", "board_id", "boards"),
        _pk("board_members"),
        sa.UniqueConstraint("board_id", "email", name="uq_board_members_board_email"),
    )
    op.create_table(
        "columns", _id(), *_org("columns"),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("stage", sa.String(12), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("wip_limit", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(300), nullable=True),
        sa.CheckConstraint("stage IN ('requested', 'in_progress', 'done')", name="ck_columns_stage_known"),
        sa.CheckConstraint("wip_limit IS NULL OR wip_limit > 0", name="ck_columns_wip_positive"),
        _fk("columns", "board_id", "boards"),
        _fk("columns", "parent_id", "columns"),
        _pk("columns"),
    )
    op.create_table(
        "lanes", _id(), *_org("lanes"),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("wip_limit", sa.Integer(), nullable=True),
        _fk("lanes", "board_id", "boards"),
        _pk("lanes"),
    )
    op.create_table(
        "cards", _id(), *_org("cards"),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("column_id", sa.Uuid(), nullable=False),
        sa.Column("lane_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Float(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("type_key", sa.String(30), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False),
        sa.Column("assignees", JSONB(), nullable=False),
        sa.Column("owner_email", sa.String(254), nullable=True),
        sa.Column("tags", JSONB(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("blocked_reason", sa.String(300), nullable=True),
        sa.Column("checklist", JSONB(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.String(160), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.Column("column_since", TZ, nullable=False),
        sa.Column("started_at", TZ, nullable=True),
        sa.Column("done_at", TZ, nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False),
        sa.Column("health", sa.String(10), nullable=True),
        sa.Column("key_result_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high', 'critical')", name="ck_cards_priority_known"),
        _fk("cards", "board_id", "boards"),
        sa.ForeignKeyConstraint(["column_id"], ["columns.id"], name="fk_cards_column_id_columns"),
        sa.ForeignKeyConstraint(["lane_id"], ["lanes.id"], name="fk_cards_lane_id_lanes"),
        _fk("cards", "parent_id", "cards", "SET NULL"),
        _fk("cards", "key_result_id", "key_results", "SET NULL"),
        _pk("cards"),
        sa.UniqueConstraint("org_id", "number", name="uq_cards_org_number"),
    )
    op.create_index("ix_cards_board_place", "cards", ["board_id", "column_id", "lane_id", "position"])
    op.create_table(
        "card_events", _id(), *_org("card_events"),
        sa.Column("card_id", sa.Uuid(), nullable=False),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("from_column_id", sa.Uuid(), nullable=True),
        sa.Column("to_column_id", sa.Uuid(), nullable=True),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column("by_name", sa.String(160), nullable=False),
        sa.Column("at", TZ, nullable=False),
        _fk("card_events", "card_id", "cards"),
        _fk("card_events", "board_id", "boards"),
        _pk("card_events"),
    )
    op.create_table(
        "comments", _id(), *_org("comments"),
        sa.Column("card_id", sa.Uuid(), nullable=False),
        sa.Column("author_email", sa.String(254), nullable=False),
        sa.Column("author_name", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("comments", "card_id", "cards"),
        _pk("comments"),
    )
    op.create_table(
        "attachments", _id(), *_org("attachments"),
        sa.Column("card_id", sa.Uuid(), nullable=True),
        sa.Column("claim", sa.String(43), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by", sa.String(254), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("attachments", "card_id", "cards"),
        _pk("attachments"),
    )
    op.create_table(
        "notices", _id(), *_org("notices"),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("card_id", sa.Uuid(), nullable=True),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.String(300), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("read_at", TZ, nullable=True),
        _fk("notices", "card_id", "cards"),
        _pk("notices"),
        sa.UniqueConstraint("org_id", "key", name="uq_notices_org_key"),
    )
    op.create_table(
        "email_log", _id(), *_org("email_log"),
        sa.Column("key", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("to", sa.String(254), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _pk("email_log"),
        sa.UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("boards", "workspace_id"), ("board_members", "board_id"), ("columns", "board_id"),
                          ("lanes", "board_id"), ("cards", "board_id"), ("cards", "parent_id"), ("card_events", "card_id"),
                          ("card_events", "board_id"), ("comments", "card_id"), ("attachments", "card_id"),
                          ("notices", "email"), ("objectives", "workspace_id"), ("key_results", "objective_id"),
                          ("checkins", "key_result_id")):
        op.create_index(f"ix_{table}_{column}", table, [column])

    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON businesses USING (id = {CURRENT_ORG}) WITH CHECK (id = {CURRENT_ORG})")
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT USAGE ON SCHEMA public TO tasks_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON businesses TO tasks_app")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO tasks_app")


def downgrade() -> None:
    for table in ("checkins", "email_log", "notices", "attachments", "comments", "card_events", "cards", "lanes", "columns",
                  "board_members", "boards", "key_results", "objectives", "workspaces", "people", "businesses"):
        op.drop_table(table)
