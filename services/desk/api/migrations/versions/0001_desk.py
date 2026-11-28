"""The service desk: desks, categories, agents, request types with their forms, tickets and their messages,
help articles and the email log, with row-level security.

The app works as the desk_app role (a role without login that the connecting user switches to). Row-level
security lets desk_app see and change only the rows of the business named in the transaction setting
app.org_id. The businesses table is not forced, so the table owner can find a business by its address for the
public help centre and inbound email, and list them for the background worker.

Revision ID: 0001
Revises:
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("desks", "categories", "agents", "request_types", "tickets", "messages", "articles", "email_log")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'desk_app') THEN
                CREATE ROLE desk_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    op.execute("GRANT desk_app TO CURRENT_USER")

    op.create_table(
        "businesses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("support_email", sa.String(254), nullable=True),
        sa.Column("emails_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("portal_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("auto_close_days", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("ticket_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_businesses"),
        sa.UniqueConstraint("slug", name="uq_businesses_slug"),
    )
    op.create_table(
        "desks",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("desks"),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("targets", JSONB(), nullable=False),
        sa.Column("inbound_token", sa.String(43), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_desks"),
        sa.UniqueConstraint("org_id", "name", name="uq_desks_org_name"),
        sa.UniqueConstraint("inbound_token", name="uq_desks_inbound_token"),
        sa.CheckConstraint("kind IN ('staff', 'customers')", name="ck_desks_kind_known"),
    )
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("categories"),
        sa.Column("desk_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_categories"),
        sa.ForeignKeyConstraint(["desk_id"], ["desks.id"], name="fk_categories_desk_id_desks", ondelete="CASCADE"),
        sa.UniqueConstraint("desk_id", "name", name="uq_categories_desk_name"),
    )
    op.create_table(
        "agents",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("agents"),
        sa.Column("desk_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("role", sa.String(5), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_agents"),
        sa.ForeignKeyConstraint(["desk_id"], ["desks.id"], name="fk_agents_desk_id_desks", ondelete="CASCADE"),
        sa.UniqueConstraint("desk_id", "email", name="uq_agents_desk_email"),
        sa.CheckConstraint("role IN ('agent', 'lead')", name="ck_agents_role_known"),
    )
    op.create_table(
        "request_types",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("request_types"),
        sa.Column("desk_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("priority", sa.String(7), nullable=False),
        sa.Column("fields", JSONB(), nullable=False, server_default="[]"),
        sa.Column("approvers", JSONB(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_request_types"),
        sa.ForeignKeyConstraint(["desk_id"], ["desks.id"], name="fk_request_types_desk_id_desks", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="fk_request_types_category_id_categories",
                                ondelete="SET NULL"),
        sa.UniqueConstraint("desk_id", "name", name="uq_request_types_desk_name"),
    )
    op.create_table(
        "tickets",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("tickets"),
        sa.Column("desk_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("type_id", sa.Uuid(), nullable=True),
        sa.Column("answers", JSONB(), nullable=False, server_default="[]"),
        sa.Column("approvals", JSONB(), nullable=False, server_default="[]"),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("priority", sa.String(7), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("context", JSONB(), nullable=False, server_default="{}"),
        sa.Column("requester_email", sa.String(254), nullable=False),
        sa.Column("requester_name", sa.String(120), nullable=False),
        sa.Column("requester_user_id", sa.Uuid(), nullable=True),
        sa.Column("assignee_email", sa.String(254), nullable=True),
        sa.Column("assignee_name", sa.String(120), nullable=True),
        sa.Column("token", sa.String(43), nullable=False),
        sa.Column("respond_by", TZ, nullable=False),
        sa.Column("resolve_by", TZ, nullable=False),
        sa.Column("first_response_at", TZ, nullable=True),
        sa.Column("respond_breached", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("resolve_breached", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("paused_at", TZ, nullable=True),
        sa.Column("resolved_at", TZ, nullable=True),
        sa.Column("closed_at", TZ, nullable=True),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("rating_comment", sa.String(500), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tickets"),
        sa.ForeignKeyConstraint(["desk_id"], ["desks.id"], name="fk_tickets_desk_id_desks", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="fk_tickets_category_id_categories", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["type_id"], ["request_types.id"], name="fk_tickets_type_id_request_types", ondelete="SET NULL"),
        sa.UniqueConstraint("org_id", "number", name="uq_tickets_org_number"),
        sa.UniqueConstraint("token", name="uq_tickets_token"),
        sa.CheckConstraint("status IN ('approval', 'new', 'open', 'waiting', 'resolved', 'closed', 'declined')",
                           name="ck_tickets_status_known"),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_tickets_priority_known"),
        sa.CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name="ck_tickets_rating_range"),
    )
    op.create_index("ix_tickets_org_status", "tickets", ["org_id", "status"])
    for column in ("desk_id", "requester_email", "assignee_email", "created_at"):
        op.create_index(f"ix_tickets_{column}", "tickets", [column])
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("messages"),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(5), nullable=False),
        sa.Column("author_kind", sa.String(9), nullable=False),
        sa.Column("author_name", sa.String(120), nullable=False),
        sa.Column("author_email", sa.String(254), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("via", sa.String(10), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_messages"),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], name="fk_messages_ticket_id_tickets", ondelete="CASCADE"),
        sa.CheckConstraint("kind IN ('reply', 'note', 'event')", name="ck_messages_kind_known"),
        sa.CheckConstraint("author_kind IN ('requester', 'agent', 'system')", name="ck_messages_author_known"),
    )
    op.create_index("ix_messages_ticket_id", "messages", ["ticket_id"])
    op.create_table(
        "articles",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("articles"),
        sa.Column("desk_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("audience", sa.String(9), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.Column("helpful", sa.Integer(), nullable=False),
        sa.Column("not_helpful", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_articles"),
        sa.ForeignKeyConstraint(["desk_id"], ["desks.id"], name="fk_articles_desk_id_desks", ondelete="SET NULL"),
        sa.CheckConstraint("audience IN ('staff', 'customers', 'all')", name="ck_articles_audience_known"),
        sa.CheckConstraint("status IN ('draft', 'published')", name="ck_articles_status_known"),
    )
    op.create_table(
        "email_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_org("email_log"),
        sa.Column("key", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("to", sa.String(254), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_email_log"),
        sa.UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("categories", "desk_id"), ("agents", "desk_id"), ("request_types", "desk_id")):
        op.create_index(f"ix_{table}_{column}", table, [column])

    # Row-level security. businesses is enabled but not forced (the owner reads it; desk_app only its own).
    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON businesses USING (id = {CURRENT_ORG}) WITH CHECK (id = {CURRENT_ORG})")
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT USAGE ON SCHEMA public TO desk_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON businesses TO desk_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON desks, categories, agents, request_types, tickets, articles TO desk_app")
    # The conversation and the email log are kept: added to, never changed or removed by the app.
    op.execute("GRANT SELECT, INSERT ON messages, email_log TO desk_app")


def downgrade() -> None:
    for table in ("email_log", "articles", "messages", "tickets", "request_types", "agents", "categories", "desks",
                  "businesses"):
        op.drop_table(table)
