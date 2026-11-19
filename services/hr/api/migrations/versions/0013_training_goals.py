"""Training in full (who must take it, sessions, files and links, quizzes, results) and goals with
steps, comments, alignment and the manager's evaluation.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("course_sessions", "course_materials", "enrollments", "quiz_questions", "quiz_attempts", "goal_milestones", "goal_comments")


def _tenant(table: str, *columns, constraints=(), parent=None) -> None:
    fks = [sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]
    if parent:
        column, target = parent
        fks.append(sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete="CASCADE"))
    op.create_table(table, sa.Column("id", sa.Uuid(), nullable=False), sa.Column("org_id", sa.Uuid(), nullable=False),
                    *columns, *fks, *constraints, sa.PrimaryKeyConstraint("id", name=f"pk_{table}"))
    op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    if parent:
        op.create_index(f"ix_{table}_{parent[0]}", table, [parent[0]])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def upgrade() -> None:
    op.add_column("courses", sa.Column("category", sa.String(60), nullable=True))
    op.add_column("courses", sa.Column("mandatory", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("courses", sa.Column("audience", sa.String(11), nullable=False, server_default="none"))
    op.add_column("courses", sa.Column("department_ids", JSONB(), nullable=False, server_default="[]"))
    op.add_column("courses", sa.Column("employee_ids", JSONB(), nullable=False, server_default="[]"))
    op.add_column("courses", sa.Column("due_date", sa.Date(), nullable=True))
    op.add_column("courses", sa.Column("due_days", sa.Integer(), nullable=True))
    op.add_column("courses", sa.Column("pass_mark", sa.Integer(), nullable=False, server_default="70"))
    op.add_column("courses", sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("courses", sa.Column("created_on", sa.Date(), nullable=True))
    op.create_check_constraint("ck_courses_audience_known", "courses", "audience IN ('none', 'everyone', 'new_joiners', 'selected')")
    op.create_check_constraint("ck_courses_pass_mark_range", "courses", "pass_mark >= 0 AND pass_mark <= 100")
    op.create_check_constraint("ck_courses_max_attempts_not_negative", "courses", "max_attempts >= 0")

    _tenant("course_sessions",
            sa.Column("course_id", sa.Uuid(), nullable=False),
            sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("location", sa.String(160), nullable=True),
            sa.Column("online_link", sa.String(500), nullable=True),
            sa.Column("trainer", sa.String(120), nullable=True),
            sa.Column("note", sa.String(500), nullable=True),
            constraints=[sa.CheckConstraint("ends_at > starts_at", name="ck_course_sessions_ends_after_start")],
            parent=("course_id", "courses"))
    _tenant("course_materials",
            sa.Column("course_id", sa.Uuid(), nullable=False),
            sa.Column("kind", sa.String(4), nullable=False),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("url", sa.String(500), nullable=True),
            sa.Column("filename", sa.String(160), nullable=True),
            sa.Column("content_type", sa.String(100), nullable=True),
            sa.Column("size", sa.Integer(), nullable=False),
            sa.Column("data", sa.LargeBinary(), nullable=True),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("user_name", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            constraints=[sa.CheckConstraint("kind IN ('file', 'link')", name="ck_course_materials_kind_known"),
                         sa.CheckConstraint("size >= 0 AND size <= 25000000", name="ck_course_materials_size_range")],
            parent=("course_id", "courses"))
    _tenant("enrollments",
            sa.Column("course_id", sa.Uuid(), nullable=False),
            sa.Column("employee_id", sa.Uuid(), nullable=False),
            sa.Column("source", sa.String(6), nullable=False),
            sa.Column("due_date", sa.Date(), nullable=True),
            sa.Column("attended", sa.Boolean(), nullable=False),
            sa.Column("completed_on", sa.Date(), nullable=True),
            sa.Column("best_score", sa.Integer(), nullable=True),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_enrollments_employee_id_employees", ondelete="CASCADE"),
            constraints=[sa.UniqueConstraint("course_id", "employee_id", name="uq_enrollments_course_employee"),
                         sa.CheckConstraint("source IN ('rule', 'manual')", name="ck_enrollments_source_known")],
            parent=("course_id", "courses"))
    op.create_index("ix_enrollments_employee_id", "enrollments", ["employee_id"])
    _tenant("quiz_questions",
            sa.Column("course_id", sa.Uuid(), nullable=False),
            sa.Column("text", sa.String(500), nullable=False),
            sa.Column("kind", sa.String(8), nullable=False),
            sa.Column("options", JSONB(), nullable=False),
            sa.Column("correct", JSONB(), nullable=False),
            sa.Column("points", sa.Integer(), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            constraints=[sa.CheckConstraint("kind IN ('single', 'multiple')", name="ck_quiz_questions_kind_known"),
                         sa.CheckConstraint("points > 0", name="ck_quiz_questions_points_positive")],
            parent=("course_id", "courses"))
    _tenant("quiz_attempts",
            sa.Column("enrollment_id", sa.Uuid(), nullable=False),
            sa.Column("answers", JSONB(), nullable=False),
            sa.Column("score", sa.Integer(), nullable=False),
            sa.Column("passed", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            parent=("enrollment_id", "enrollments"))

    op.add_column("goals", sa.Column("parent_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_goals_parent_id_goals", "goals", "goals", ["parent_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_goals_parent_id", "goals", ["parent_id"])
    op.add_column("goals", sa.Column("rating", sa.Integer(), nullable=True))
    op.add_column("goals", sa.Column("evaluation", sa.String(2000), nullable=True))
    op.add_column("goals", sa.Column("evaluated_by", sa.String(120), nullable=True))
    op.add_column("goals", sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True))
    _tenant("goal_milestones",
            sa.Column("goal_id", sa.Uuid(), nullable=False),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("done_on", sa.Date(), nullable=True),
            sa.Column("position", sa.Integer(), nullable=False),
            parent=("goal_id", "goals"))
    _tenant("goal_comments",
            sa.Column("goal_id", sa.Uuid(), nullable=False),
            sa.Column("author", sa.String(120), nullable=False),
            sa.Column("text", sa.String(2000), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            parent=("goal_id", "goals"))


def downgrade() -> None:
    for table in ("goal_comments", "goal_milestones"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
    for column in ("evaluated_at", "evaluated_by", "evaluation", "rating"):
        op.drop_column("goals", column)
    op.drop_index("ix_goals_parent_id", "goals")
    op.drop_constraint("fk_goals_parent_id_goals", "goals", type_="foreignkey")
    op.drop_column("goals", "parent_id")
    for table in ("quiz_attempts", "quiz_questions", "enrollments", "course_materials", "course_sessions"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
    for name in ("ck_courses_max_attempts_not_negative", "ck_courses_pass_mark_range", "ck_courses_audience_known"):
        op.drop_constraint(name, "courses", type_="check")
    for column in ("created_on", "max_attempts", "pass_mark", "due_days", "due_date", "employee_ids", "department_ids",
                   "audience", "mandatory", "category"):
        op.drop_column("courses", column)
