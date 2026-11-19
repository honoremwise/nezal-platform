"""Surveys with their own questions (satisfaction, pulse...), drafts, closing date and results by
department. Existing one-question surveys keep their answers: the 0-10 question and the comment
become questions q1 and q2.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TABLES = ("surveys", "survey_responses")


def _owner_sees_all(on: bool) -> None:
    """Row-level security is forced even on the tables' owner; lift it while existing rows are copied."""
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} {'NO FORCE' if on else 'FORCE'} ROW LEVEL SECURITY")


def upgrade() -> None:
    _owner_sees_all(True)
    op.add_column("surveys", sa.Column("title", sa.String(160), nullable=True))
    op.add_column("surveys", sa.Column("description", sa.String(1000), nullable=True))
    op.add_column("surveys", sa.Column("questions", JSONB(), nullable=True))
    op.add_column("surveys", sa.Column("by_department", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("surveys", sa.Column("closes_on", sa.Date(), nullable=True))
    op.add_column("surveys", sa.Column("opened_at", TZ, nullable=True))
    op.add_column("surveys", sa.Column("closed_at", TZ, nullable=True))
    op.execute("""
        UPDATE surveys SET title = left(question, 160), opened_at = created_at,
            questions = jsonb_build_array(
                jsonb_build_object('id', 'q1', 'type', 'nps', 'text', question, 'options', '[]'::jsonb, 'required', true),
                jsonb_build_object('id', 'q2', 'type', 'text', 'text', 'Anything to add?', 'options', '[]'::jsonb, 'required', false))
    """)
    op.alter_column("surveys", "title", nullable=False)
    op.alter_column("surveys", "questions", nullable=False)
    op.alter_column("surveys", "by_department", server_default=None)
    op.drop_column("surveys", "question")
    op.drop_constraint("ck_surveys_status_known", "surveys", type_="check")
    op.create_check_constraint("ck_surveys_status_known", "surveys", "status IN ('draft', 'open', 'closed')")

    op.add_column("survey_responses", sa.Column("answers", JSONB(), nullable=True))
    op.add_column("survey_responses", sa.Column("department", sa.String(80), nullable=True))
    op.execute("""
        UPDATE survey_responses SET answers = jsonb_strip_nulls(jsonb_build_object('q1', score, 'q2', comment))
    """)
    op.alter_column("survey_responses", "answers", nullable=False)
    op.drop_constraint("ck_survey_responses_score_range", "survey_responses", type_="check")
    op.drop_column("survey_responses", "score")
    op.drop_column("survey_responses", "comment")
    _owner_sees_all(False)


def downgrade() -> None:
    _owner_sees_all(True)
    op.add_column("survey_responses", sa.Column("score", sa.Integer(), nullable=True))
    op.add_column("survey_responses", sa.Column("comment", sa.String(2000), nullable=True))
    op.execute("""
        UPDATE survey_responses SET
            score = LEAST(GREATEST(COALESCE(CASE WHEN jsonb_typeof(answers->'q1') = 'number' THEN (answers->>'q1')::numeric::int END, 0), 0), 10),
            comment = left(CASE WHEN jsonb_typeof(answers->'q2') = 'string' THEN answers->>'q2' END, 2000)
    """)
    op.alter_column("survey_responses", "score", nullable=False)
    op.create_check_constraint("ck_survey_responses_score_range", "survey_responses", "score >= 0 AND score <= 10")
    op.drop_column("survey_responses", "department")
    op.drop_column("survey_responses", "answers")

    op.execute("DELETE FROM surveys WHERE status = 'draft'")
    op.drop_constraint("ck_surveys_status_known", "surveys", type_="check")
    op.create_check_constraint("ck_surveys_status_known", "surveys", "status IN ('open', 'closed')")
    op.add_column("surveys", sa.Column("question", sa.String(300), nullable=True))
    op.execute("UPDATE surveys SET question = left(COALESCE(questions->0->>'text', title), 300)")
    op.alter_column("surveys", "question", nullable=False)
    for column in ("closed_at", "opened_at", "closes_on", "by_department", "questions", "description", "title"):
        op.drop_column("surveys", column)
    _owner_sees_all(False)
