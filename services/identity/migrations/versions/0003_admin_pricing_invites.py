"""Super admins, company suspension, public prices, invitations, access requests and the audit log.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("is_platform_admin", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column(
        "organizations", sa.Column("status", sa.String(20), nullable=False, server_default="active")
    )
    op.create_check_constraint(
        "ck_organizations_status_known", "organizations", "status IN ('active', 'suspended')"
    )
    op.add_column("applications", sa.Column("description", sa.String(300), nullable=True))

    op.create_table(
        "price_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("model", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("period", sa.String(10), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_price_plans"),
        sa.ForeignKeyConstraint(
            ["application_code"], ["applications.code"], name="fk_price_plans_application_code_applications"
        ),
        sa.CheckConstraint("model IN ('per_business', 'per_user_range')", name="ck_price_plans_model_known"),
        sa.CheckConstraint("period IN ('month', 'year')", name="ck_price_plans_period_known"),
    )
    op.create_index("ix_price_plans_application_code", "price_plans", ["application_code"])

    op.create_table(
        "price_tiers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("min_users", sa.Integer(), nullable=False),
        sa.Column("max_users", sa.Integer(), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_price_tiers"),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["price_plans.id"], name="fk_price_tiers_plan_id_price_plans", ondelete="CASCADE"
        ),
        sa.CheckConstraint("amount >= 0", name="ck_price_tiers_amount_not_negative"),
        sa.CheckConstraint("min_users >= 1", name="ck_price_tiers_min_users_positive"),
        sa.CheckConstraint("max_users IS NULL OR max_users >= min_users", name="ck_price_tiers_range_ordered"),
    )
    op.create_index("ix_price_tiers_plan_id", "price_tiers", ["plan_id"])

    op.add_column("subscriptions", sa.Column("price_plan_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_subscriptions_price_plan_id_price_plans",
        "subscriptions",
        "price_plans",
        ["price_plan_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("invited_by_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", TZ, nullable=False),
        sa.Column("accepted_at", TZ, nullable=True),
        sa.Column("revoked_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_invitations"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_invitations_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by_id"], ["users.id"], name="fk_invitations_invited_by_id_users", ondelete="SET NULL"
        ),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
    )
    op.create_index("ix_invitations_organization_id", "invitations", ["organization_id"])

    op.create_table(
        "access_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("business_name", sa.String(160), nullable=False),
        sa.Column("business_type", sa.String(20), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("applications", sa.String(200), nullable=False),
        sa.Column("users", sa.Integer(), nullable=True),
        sa.Column("message", sa.String(1000), nullable=True),
        sa.Column("locale", sa.String(5), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_access_requests"),
        sa.CheckConstraint("status IN ('new', 'set_up', 'declined')", name="ck_access_requests_status_known"),
    )
    op.create_index("ix_access_requests_email", "access_requests", ["email"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("target", sa.String(120), nullable=False),
        sa.Column("details", sa.String(2000), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name="fk_audit_logs_actor_id_users", ondelete="SET NULL"
        ),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("access_requests")
    op.drop_table("invitations")
    op.drop_constraint("fk_subscriptions_price_plan_id_price_plans", "subscriptions", type_="foreignkey")
    op.drop_column("subscriptions", "price_plan_id")
    op.drop_table("price_tiers")
    op.drop_table("price_plans")
    op.drop_column("applications", "description")
    op.drop_constraint("ck_organizations_status_known", "organizations", type_="check")
    op.drop_column("organizations", "status")
    op.drop_column("users", "is_platform_admin")
