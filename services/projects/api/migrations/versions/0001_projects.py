"""Nezal Projects: teams, projects and their members, sections, tasks (subtasks, dependencies, stories), files,
the Inbox and the email log, project status updates, portfolios, goals and their updates, with row-level security.

The app works as the projects_app role (a role without login that the connecting user switches to). Row-level
security lets projects_app see and change only the rows of the business named in the transaction setting app.org_id.

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("people", "teams", "projects", "project_members", "sections", "tasks", "task_dependencies", "stories",
          "attachments", "notices", "email_log", "status_updates", "portfolios", "portfolio_projects", "goals",
          "goal_updates", "goal_projects")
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
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'projects_app') THEN
                CREATE ROLE projects_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    op.execute("GRANT projects_app TO CURRENT_USER")

    op.create_table(
        "businesses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("emails_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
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
        "teams", _id(), *_org("teams"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _pk("teams"),
    )
    op.create_table(
        "projects", _id(), *_org("projects"),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("icon", sa.String(20), nullable=False),
        sa.Column("owner_email", sa.String(254), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(12), nullable=True),
        sa.Column("is_private", sa.Boolean(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), nullable=False),
        sa.Column("default_view", sa.String(12), nullable=False),
        sa.Column("created_by", sa.String(254), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _fk("projects", "team_id", "teams", "SET NULL"),
        _pk("projects"),
    )
    op.create_table(
        "project_members", _id(), *_org("project_members"),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        _fk("project_members", "project_id", "projects"),
        _pk("project_members"),
        sa.UniqueConstraint("project_id", "email", name="uq_project_members_project_email"),
    )
    op.create_table(
        "sections", _id(), *_org("sections"),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("position", sa.Float(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("sections", "project_id", "projects"),
        _pk("sections"),
    )
    op.create_table(
        "tasks", _id(), *_org("tasks"),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("section_id", sa.Uuid(), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("assignee_email", sa.String(254), nullable=True),
        sa.Column("assigned_at", TZ, nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("priority", sa.String(8), nullable=True),
        sa.Column("completed", sa.Boolean(), nullable=False),
        sa.Column("completed_at", TZ, nullable=True),
        sa.Column("completed_by", sa.String(160), nullable=True),
        sa.Column("is_milestone", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Float(), nullable=False),
        sa.Column("my_bucket", sa.String(10), nullable=False),
        sa.Column("my_position", sa.Float(), nullable=False),
        sa.Column("likes", JSONB(), nullable=False),
        sa.Column("followers", JSONB(), nullable=False),
        sa.Column("tags", JSONB(), nullable=False),
        sa.Column("created_by", sa.String(254), nullable=False),
        sa.Column("created_by_name", sa.String(160), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _fk("tasks", "project_id", "projects"),
        _fk("tasks", "section_id", "sections", "SET NULL"),
        _fk("tasks", "parent_id", "tasks"),
        _pk("tasks"),
    )
    op.create_table(
        "task_dependencies", _id(), *_org("task_dependencies"),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("blocked_by_id", sa.Uuid(), nullable=False),
        _fk("task_dependencies", "task_id", "tasks"),
        _fk("task_dependencies", "blocked_by_id", "tasks"),
        _pk("task_dependencies"),
        sa.UniqueConstraint("task_id", "blocked_by_id", name="uq_task_dependencies_task_blocked"),
    )
    op.create_table(
        "stories", _id(), *_org("stories"),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("by_email", sa.String(254), nullable=False),
        sa.Column("by_name", sa.String(160), nullable=False),
        sa.Column("likes", JSONB(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("stories", "task_id", "tasks"),
        _pk("stories"),
    )
    op.create_table(
        "attachments", _id(), *_org("attachments"),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("claim", sa.String(43), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by", sa.String(254), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("attachments", "task_id", "tasks"),
        _pk("attachments"),
    )
    op.create_table(
        "notices", _id(), *_org("notices"),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("body", sa.String(500), nullable=False),
        sa.Column("by_name", sa.String(160), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("read_at", TZ, nullable=True),
        sa.Column("archived_at", TZ, nullable=True),
        _fk("notices", "task_id", "tasks"),
        _fk("notices", "project_id", "projects"),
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
    op.create_table(
        "status_updates", _id(), *_org("status_updates"),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("by_email", sa.String(254), nullable=False),
        sa.Column("by_name", sa.String(160), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("status_updates", "project_id", "projects"),
        _pk("status_updates"),
    )
    op.create_table(
        "portfolios", _id(), *_org("portfolios"),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("owner_email", sa.String(254), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _pk("portfolios"),
    )
    op.create_table(
        "portfolio_projects", _id(), *_org("portfolio_projects"),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        _fk("portfolio_projects", "portfolio_id", "portfolios"),
        _fk("portfolio_projects", "project_id", "projects"),
        _pk("portfolio_projects"),
        sa.UniqueConstraint("portfolio_id", "project_id", name="uq_portfolio_projects_portfolio_project"),
    )
    op.create_table(
        "goals", _id(), *_org("goals"),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("owner_email", sa.String(254), nullable=True),
        sa.Column("period", sa.String(30), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("metric", sa.String(12), nullable=False),
        sa.Column("unit", sa.String(20), nullable=True),
        sa.Column("start_value", sa.Float(), nullable=False),
        sa.Column("target_value", sa.Float(), nullable=False),
        sa.Column("current_value", sa.Float(), nullable=False),
        sa.Column("status", sa.String(12), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _fk("goals", "parent_id", "goals", "SET NULL"),
        _fk("goals", "team_id", "teams", "SET NULL"),
        _pk("goals"),
    )
    op.create_table(
        "goal_updates", _id(), *_org("goal_updates"),
        sa.Column("goal_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("status", sa.String(12), nullable=True),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("by_name", sa.String(160), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("goal_updates", "goal_id", "goals"),
        _pk("goal_updates"),
    )
    op.create_table(
        "goal_projects", _id(), *_org("goal_projects"),
        sa.Column("goal_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        _fk("goal_projects", "goal_id", "goals"),
        _fk("goal_projects", "project_id", "projects"),
        _pk("goal_projects"),
        sa.UniqueConstraint("goal_id", "project_id", name="uq_goal_projects_goal_project"),
    )

    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("projects", "team_id"), ("project_members", "project_id"), ("sections", "project_id"),
                          ("tasks", "project_id"), ("tasks", "section_id"), ("tasks", "parent_id"), ("tasks", "assignee_email"),
                          ("task_dependencies", "task_id"), ("task_dependencies", "blocked_by_id"), ("stories", "task_id"),
                          ("attachments", "task_id"), ("notices", "email"), ("status_updates", "project_id"),
                          ("portfolio_projects", "portfolio_id"), ("portfolio_projects", "project_id"), ("goals", "parent_id"),
                          ("goals", "team_id"), ("goal_updates", "goal_id"), ("goal_projects", "goal_id"),
                          ("goal_projects", "project_id")):
        op.create_index(f"ix_{table}_{column}", table, [column])
    op.create_index("ix_tasks_project_place", "tasks", ["project_id", "section_id", "position"])

    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON businesses USING (id = {CURRENT_ORG}) WITH CHECK (id = {CURRENT_ORG})")
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT USAGE ON SCHEMA public TO projects_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON businesses TO projects_app")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO projects_app")


def downgrade() -> None:
    for table in ("goal_projects", "goal_updates", "goals", "portfolio_projects", "portfolios", "status_updates", "email_log",
                  "notices", "attachments", "stories", "task_dependencies", "tasks", "sections", "project_members", "projects",
                  "teams", "people", "businesses"):
        op.drop_table(table)
