"""Payroll rates kept by super admins (PAYE bands, RSSB pension, maternity, occupational hazards, CBHI).

Starts with Rwanda's rates as published (checked November 2026):
PAYE bands - RRA; pension 6% + 6% from 2025 rising 1% + 1% each year to 10% + 10% in 2030 -
Presidential Order No 086/01 of 13 December 2024; maternity 0.3% + 0.3%, occupational hazards 2%,
CBHI 0.5% of net pay - PwC Worldwide Tax Summaries, Rwanda.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-19
"""
import uuid
from datetime import date, datetime, timezone

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

BANDS = [[60000, "0"], [100000, "0.10"], [200000, "0.20"], [None, "0.30"]]
NOTE = "Published rates: RRA (PAYE), Presidential Order 086/01 of 13 Dec 2024 (pension), RSSB (maternity, hazards, CBHI)."


def upgrade() -> None:
    table = op.create_table(
        "payroll_rate_sets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("paye_bands", JSONB(), nullable=False),
        sa.Column("pension_ee", sa.String(8), nullable=False),
        sa.Column("pension_er", sa.String(8), nullable=False),
        sa.Column("maternity_ee", sa.String(8), nullable=False),
        sa.Column("maternity_er", sa.String(8), nullable=False),
        sa.Column("hazards", sa.String(8), nullable=False),
        sa.Column("cbhi", sa.String(8), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("updated_by", sa.String(120), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_payroll_rate_sets"),
        sa.UniqueConstraint("country", "starts_on", name="uq_payroll_rate_sets_country_starts_on"),
    )
    now = datetime.now(timezone.utc)
    op.bulk_insert(table, [
        {"id": uuid.uuid4(), "country": "RW", "starts_on": date(year, 1, 1), "paye_bands": BANDS,
         "pension_ee": pension, "pension_er": pension, "maternity_ee": "0.003", "maternity_er": "0.003",
         "hazards": "0.02", "cbhi": "0.005", "note": NOTE, "updated_by": "Nezal", "updated_at": now}
        for year, pension in ((2025, "0.06"), (2027, "0.07"), (2028, "0.08"), (2029, "0.09"), (2030, "0.10"))
    ])


def downgrade() -> None:
    op.drop_table("payroll_rate_sets")
