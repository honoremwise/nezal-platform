"""Salary scales kept by super admins (levels, indexes, index value), picked by HR for positions.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "salary_scales",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("index_value", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("updated_by", sa.String(120), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("country", "name", name="uq_salary_scales_country_name"),
        sa.CheckConstraint("index_value > 0", name="ck_salary_scales_index_value_positive"),
        sa.PrimaryKeyConstraint("id", name="pk_salary_scales"),
    )
    op.create_table(
        "scale_levels",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scale_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["scale_id"], ["salary_scales.id"], name="fk_scale_levels_scale_id_salary_scales", ondelete="CASCADE"),
        sa.UniqueConstraint("scale_id", "level", name="uq_scale_levels_scale_level"),
        sa.CheckConstraint("index > 0", name="ck_scale_levels_index_positive"),
        sa.PrimaryKeyConstraint("id", name="pk_scale_levels"),
    )
    op.create_index("ix_scale_levels_scale_id", "scale_levels", ["scale_id"])


def downgrade() -> None:
    op.drop_table("scale_levels")
    op.drop_table("salary_scales")
