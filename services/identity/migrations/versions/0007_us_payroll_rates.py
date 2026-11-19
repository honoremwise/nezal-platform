"""US payroll rules beside Rwanda's: a rules column for countries whose rules do not fit the
Rwanda columns, and the 2026 US federal rules (IRS Pub 15-T, SSA wage base, FUTA).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-19
"""
import uuid
from datetime import date, datetime, timezone

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.us_payroll import NOTE_2026, US_2026

    op.add_column("payroll_rate_sets", sa.Column("rules", JSONB(), nullable=True))
    table = sa.table("payroll_rate_sets", sa.column("id", sa.Uuid()), sa.column("country", sa.String()),
                     sa.column("starts_on", sa.Date()), sa.column("paye_bands", JSONB()),
                     *[sa.column(c, sa.String()) for c in ("pension_ee", "pension_er", "maternity_ee", "maternity_er",
                                                          "hazards", "cbhi", "note", "updated_by")],
                     sa.column("rules", JSONB()), sa.column("updated_at", sa.DateTime(timezone=True)))
    op.bulk_insert(table, [{"id": uuid.uuid4(), "country": "US", "starts_on": date(2026, 1, 1), "paye_bands": [],
                            "pension_ee": "0", "pension_er": "0", "maternity_ee": "0", "maternity_er": "0", "hazards": "0",
                            "cbhi": "0", "rules": US_2026, "note": NOTE_2026, "updated_by": "Nezal",
                            "updated_at": datetime.now(timezone.utc)}])


def downgrade() -> None:
    op.execute("DELETE FROM payroll_rate_sets WHERE country <> 'RW'")
    op.drop_column("payroll_rate_sets", "rules")
