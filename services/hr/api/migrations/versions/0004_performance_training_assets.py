"""Performance (goals, review cycles and reviews), training, company assets, announcements and
anonymous staff surveys.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ('goals', 'review_cycles', 'reviews', 'courses', 'trainings', 'assets', 'asset_events', 'announcements', 'surveys', 'survey_responses')


def fk(table, column, target, ondelete=None):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "goals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_goals_org_id_businesses", ondelete="CASCADE"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        fk("goals", "employee_id", "employees", "CASCADE"),
        sa.CheckConstraint("progress >= 0 AND progress <= 100", name="ck_goals_progress_range"),
        sa.CheckConstraint("status IN ('open', 'done', 'dropped')", name="ck_goals_status_known"),
        sa.PrimaryKeyConstraint("id", name="pk_goals"),
    )
    op.create_table(
        "review_cycles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_review_cycles_org_id_businesses", ondelete="CASCADE"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("questions", JSONB(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_review_cycles_status_known"),
        sa.PrimaryKeyConstraint("id", name="pk_review_cycles"),
    )
    op.create_table(
        "reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_reviews_org_id_businesses", ondelete="CASCADE"),
        sa.Column("cycle_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("self_answers", JSONB(), nullable=True),
        sa.Column("self_rating", sa.Integer(), nullable=True),
        sa.Column("self_done_at", TZ, nullable=True),
        sa.Column("manager_answers", JSONB(), nullable=True),
        sa.Column("manager_rating", sa.Integer(), nullable=True),
        sa.Column("manager_done_at", TZ, nullable=True),
        sa.Column("manager_name", sa.String(120), nullable=True),
        fk("reviews", "cycle_id", "review_cycles", "CASCADE"),
        fk("reviews", "employee_id", "employees", "CASCADE"),
        sa.UniqueConstraint("cycle_id", "employee_id", name="uq_reviews_cycle_employee"),
        sa.CheckConstraint("self_rating IS NULL OR (self_rating >= 1 AND self_rating <= 5)", name="ck_reviews_self_rating_range"),
        sa.CheckConstraint("manager_rating IS NULL OR (manager_rating >= 1 AND manager_rating <= 5)", name="ck_reviews_manager_rating_range"),
        sa.PrimaryKeyConstraint("id", name="pk_reviews"),
    )
    op.create_table(
        "courses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_courses_org_id_businesses", ondelete="CASCADE"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("valid_months", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("org_id", "name", name="uq_courses_org_name"),
        sa.CheckConstraint("valid_months IS NULL OR valid_months > 0", name="ck_courses_valid_months_positive"),
        sa.PrimaryKeyConstraint("id", name="pk_courses"),
    )
    op.create_table(
        "trainings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_trainings_org_id_businesses", ondelete="CASCADE"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("completed_on", sa.Date(), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        fk("trainings", "employee_id", "employees", "CASCADE"),
        fk("trainings", "course_id", "courses", "CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_trainings"),
    )
    op.create_table(
        "assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_assets_org_id_businesses", ondelete="CASCADE"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(60), nullable=True),
        sa.Column("serial", sa.String(80), nullable=True),
        sa.Column("value", sa.Integer(), nullable=True),
        sa.Column("purchased_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        fk("assets", "employee_id", "employees", "SET NULL"),
        sa.CheckConstraint("status IN ('available', 'assigned', 'retired')", name="ck_assets_status_known"),
        sa.CheckConstraint("value IS NULL OR value >= 0", name="ck_assets_value_not_negative"),
        sa.PrimaryKeyConstraint("id", name="pk_assets"),
    )
    op.create_table(
        "asset_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_asset_events_org_id_businesses", ondelete="CASCADE"),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("on", sa.Date(), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        fk("asset_events", "asset_id", "assets", "CASCADE"),
        fk("asset_events", "employee_id", "employees", "SET NULL"),
        sa.CheckConstraint("kind IN ('assigned', 'returned', 'retired')", name="ck_asset_events_kind_known"),
        sa.PrimaryKeyConstraint("id", name="pk_asset_events"),
    )
    op.create_table(
        "announcements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_announcements_org_id_businesses", ondelete="CASCADE"),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.String(5000), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_announcements"),
    )
    op.create_table(
        "surveys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_surveys_org_id_businesses", ondelete="CASCADE"),
        sa.Column("question", sa.String(300), nullable=False),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_surveys_status_known"),
        sa.PrimaryKeyConstraint("id", name="pk_surveys"),
    )
    op.create_table(
        "survey_responses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_survey_responses_org_id_businesses", ondelete="CASCADE"),
        sa.Column("survey_id", sa.Uuid(), nullable=False),
        sa.Column("voter", sa.String(64), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("comment", sa.String(2000), nullable=True),
        sa.Column("day", sa.Date(), nullable=False),
        fk("survey_responses", "survey_id", "surveys", "CASCADE"),
        sa.UniqueConstraint("survey_id", "voter", name="uq_survey_responses_survey_voter"),
        sa.CheckConstraint("score >= 0 AND score <= 10", name="ck_survey_responses_score_range"),
        sa.PrimaryKeyConstraint("id", name="pk_survey_responses"),
    )
    op.create_index("ix_goals_employee_id", "goals", ["employee_id"])
    op.create_index("ix_reviews_cycle_id", "reviews", ["cycle_id"])
    op.create_index("ix_reviews_employee_id", "reviews", ["employee_id"])
    op.create_index("ix_trainings_employee_id", "trainings", ["employee_id"])
    op.create_index("ix_trainings_course_id", "trainings", ["course_id"])
    op.create_index("ix_assets_status", "assets", ["status"])
    op.create_index("ix_assets_employee_id", "assets", ["employee_id"])
    op.create_index("ix_asset_events_asset_id", "asset_events", ["asset_id"])
    op.create_index("ix_announcements_created_at", "announcements", ["created_at"])
    op.create_index("ix_survey_responses_survey_id", "survey_responses", ["survey_id"])
    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    # Survey answers are kept as given.
    op.execute("REVOKE UPDATE, DELETE ON survey_responses FROM hr_app")


def downgrade() -> None:
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
