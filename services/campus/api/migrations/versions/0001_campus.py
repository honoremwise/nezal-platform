"""Nezal Campus: the university's structure (schools, departments, programmes, modules, curriculum, academic
years and teaching periods, grading scales) and its students, with row-level security.

The app works as the campus_app role (no login; the connecting user switches to it). Row-level security lets it
see and change only the rows of the university named in the transaction setting app.org_id. The businesses table
is not forced, so the table owner can find a university by its address (public admissions pages later).

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("schools", "departments", "grading_scales", "programmes", "modules", "curriculum", "academic_years",
          "periods", "students")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def _id(table: str) -> list:
    return [sa.Column("id", sa.Uuid(), nullable=False), sa.PrimaryKeyConstraint("id", name=f"pk_{table}")]


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'campus_app') THEN
                CREATE ROLE campus_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    op.execute("GRANT campus_app TO CURRENT_USER")

    op.create_table(
        "businesses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("reg_number_format", sa.String(60), nullable=False, server_default="{year}/{seq:05d}"),
        sa.Column("student_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_businesses"),
        sa.UniqueConstraint("slug", name="uq_businesses_slug"),
    )
    op.create_table(
        "schools", *_id("schools"), *_org("schools"),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("org_id", "code", name="uq_schools_org_code"),
    )
    op.create_table(
        "departments", *_id("departments"), *_org("departments"),
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], name="fk_departments_school_id_schools", ondelete="RESTRICT"),
        sa.UniqueConstraint("org_id", "code", name="uq_departments_org_code"),
    )
    op.create_table(
        "grading_scales", *_id("grading_scales"), *_org("grading_scales"),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("bands", JSONB(), nullable=False),
        sa.Column("classify_by", sa.String(8), nullable=False),
        sa.Column("classes", JSONB(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("org_id", "name", name="uq_grading_scales_org_name"),
        sa.CheckConstraint("classify_by IN ('gpa', 'average')", name="ck_grading_scales_classify_by_known"),
    )
    op.create_table(
        "programmes", *_id("programmes"), *_org("programmes"),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("level", sa.String(24), nullable=False),
        sa.Column("duration_years", sa.Integer(), nullable=False),
        sa.Column("credits_required", sa.Integer(), nullable=False),
        sa.Column("grading_scale_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], name="fk_programmes_department_id_departments", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["grading_scale_id"], ["grading_scales.id"], name="fk_programmes_grading_scale_id_grading_scales", ondelete="SET NULL"),
        sa.UniqueConstraint("org_id", "code", name="uq_programmes_org_code"),
        sa.CheckConstraint("duration_years BETWEEN 1 AND 10", name="ck_programmes_duration_range"),
        sa.CheckConstraint("credits_required >= 0", name="ck_programmes_credits_positive"),
    )
    op.create_table(
        "modules", *_id("modules"), *_org("modules"),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("assessment", JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], name="fk_modules_department_id_departments", ondelete="RESTRICT"),
        sa.UniqueConstraint("org_id", "code", name="uq_modules_org_code"),
        sa.CheckConstraint("credits > 0 AND credits <= 120", name="ck_modules_credits_range"),
    )
    op.create_table(
        "curriculum", *_id("curriculum"), *_org("curriculum"),
        sa.Column("programme_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("study_year", sa.Integer(), nullable=False),
        sa.Column("period_position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.ForeignKeyConstraint(["programme_id"], ["programmes.id"], name="fk_curriculum_programme_id_programmes", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["module_id"], ["modules.id"], name="fk_curriculum_module_id_modules", ondelete="RESTRICT"),
        sa.UniqueConstraint("programme_id", "module_id", name="uq_curriculum_programme_module"),
        sa.CheckConstraint("kind IN ('core', 'elective')", name="ck_curriculum_kind_known"),
        sa.CheckConstraint("study_year BETWEEN 1 AND 10 AND period_position BETWEEN 1 AND 6", name="ck_curriculum_place_range"),
    )
    op.create_table(
        "academic_years", *_id("academic_years"), *_org("academic_years"),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("org_id", "name", name="uq_academic_years_org_name"),
        sa.CheckConstraint("ends_on > starts_on", name="ck_academic_years_ends_after_start"),
    )
    op.create_table(
        "periods", *_id("periods"), *_org("periods"),
        sa.Column("year_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["year_id"], ["academic_years.id"], name="fk_periods_year_id_academic_years", ondelete="CASCADE"),
        sa.UniqueConstraint("year_id", "position", name="uq_periods_year_position"),
        sa.CheckConstraint("ends_on > starts_on", name="ck_periods_ends_after_start"),
    )
    op.create_table(
        "students", *_id("students"), *_org("students"),
        sa.Column("reg_number", sa.String(40), nullable=False),
        sa.Column("first_name", sa.String(80), nullable=False),
        sa.Column("last_name", sa.String(80), nullable=False),
        sa.Column("other_names", sa.String(80), nullable=True),
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("national_id", sa.String(40), nullable=True),
        sa.Column("nationality", sa.String(60), nullable=True),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("guardian_name", sa.String(120), nullable=True),
        sa.Column("guardian_phone", sa.String(32), nullable=True),
        sa.Column("programme_id", sa.Uuid(), nullable=False),
        sa.Column("study_year", sa.Integer(), nullable=False),
        sa.Column("intake", sa.String(40), nullable=True),
        sa.Column("admitted_on", sa.Date(), nullable=True),
        sa.Column("sponsor", sa.String(12), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.ForeignKeyConstraint(["programme_id"], ["programmes.id"], name="fk_students_programme_id_programmes", ondelete="RESTRICT"),
        sa.UniqueConstraint("org_id", "reg_number", name="uq_students_org_reg_number"),
        sa.CheckConstraint("status IN ('active', 'suspended', 'deferred', 'withdrawn', 'graduated')", name="ck_students_status_known"),
        sa.CheckConstraint("study_year BETWEEN 1 AND 10", name="ck_students_study_year_range"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("departments", "school_id"), ("programmes", "department_id"), ("modules", "department_id"),
                          ("curriculum", "programme_id"), ("curriculum", "module_id"), ("periods", "year_id"),
                          ("students", "programme_id"), ("students", "email"), ("students", "status")):
        op.create_index(f"ix_{table}_{column}", table, [column])

    # Row-level security. businesses is enabled but not forced (the owner reads it; campus_app only its own).
    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON businesses USING (id = {CURRENT_ORG}) WITH CHECK (id = {CURRENT_ORG})")
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT USAGE ON SCHEMA public TO campus_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON businesses TO campus_app")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO campus_app")


def downgrade() -> None:
    for table in ("students", "periods", "academic_years", "curriculum", "modules", "programmes", "grading_scales",
                  "departments", "schools", "businesses"):
        op.drop_table(table)
