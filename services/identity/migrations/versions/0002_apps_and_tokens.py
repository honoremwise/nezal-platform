"""Business short names, applications, subscriptions, OIDC clients and authorization codes.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-18
"""
import re
import unicodedata

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def _slug(name: str, taken: set[str], fallback: str) -> str:
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:28].strip("-")
    if len(text) < 3:
        text = fallback
    candidate, n = text, 2
    while candidate in taken:
        candidate = f"{text}-{n}"
        n += 1
    taken.add(candidate)
    return candidate


def upgrade() -> None:
    # Short names for businesses that already exist.
    op.add_column("organizations", sa.Column("slug", sa.String(32), nullable=True))
    conn = op.get_bind()
    taken: set[str] = set()
    for org_id, name in conn.execute(sa.text("SELECT id, name FROM organizations ORDER BY created_at")):
        slug = _slug(name, taken, f"business-{str(org_id)[:6]}")
        conn.execute(sa.text("UPDATE organizations SET slug = :s WHERE id = :i"), {"s": slug, "i": org_id})
    with op.batch_alter_table("organizations") as batch:
        batch.alter_column("slug", existing_type=sa.String(32), nullable=False)
        batch.create_unique_constraint("uq_organizations_slug", ["slug"])

    op.create_table(
        "applications",
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("code", name="pk_applications"),
    )
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("application_code", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("plan", sa.String(30), nullable=False),
        sa.Column("started_at", TZ, nullable=False),
        sa.Column("ends_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_subscriptions"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_subscriptions_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["application_code"], ["applications.code"], name="fk_subscriptions_application_code_applications"
        ),
        sa.UniqueConstraint("organization_id", "application_code", name="uq_subscriptions_org_app"),
        sa.CheckConstraint(
            "status IN ('trial', 'active', 'past_due', 'cancelled')", name="ck_subscriptions_status_known"
        ),
    )
    op.create_index("ix_subscriptions_organization_id", "subscriptions", ["organization_id"])

    op.create_table(
        "oauth_clients",
        sa.Column("client_id", sa.String(60), nullable=False),
        sa.Column("application_code", sa.String(30), nullable=False),
        sa.Column("redirect_uri_template", sa.String(255), nullable=False),
        sa.PrimaryKeyConstraint("client_id", name="pk_oauth_clients"),
        sa.ForeignKeyConstraint(
            ["application_code"], ["applications.code"], name="fk_oauth_clients_application_code_applications"
        ),
    )
    op.create_table(
        "authorization_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("client_id", sa.String(60), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("redirect_uri", sa.String(500), nullable=False),
        sa.Column("code_challenge", sa.String(128), nullable=False),
        sa.Column("nonce", sa.String(255), nullable=True),
        sa.Column("expires_at", TZ, nullable=False),
        sa.Column("used_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_authorization_codes"),
        sa.ForeignKeyConstraint(
            ["client_id"], ["oauth_clients.client_id"], name="fk_authorization_codes_client_id_oauth_clients"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_authorization_codes_user_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_authorization_codes_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("code_hash", name="uq_authorization_codes_code_hash"),
    )
    op.create_index("ix_authorization_codes_user_id", "authorization_codes", ["user_id"])


def downgrade() -> None:
    op.drop_table("authorization_codes")
    op.drop_table("oauth_clients")
    op.drop_table("subscriptions")
    op.drop_table("applications")
    with op.batch_alter_table("organizations") as batch:
        batch.drop_constraint("uq_organizations_slug", type_="unique")
        batch.drop_column("slug")
