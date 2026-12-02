"""Mission money forms: days of allowance filled from the dates, a daily allowance and a total worked out.
Only forms still as they were made (the starter "Mission money") change; forms a company changed stay.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for type_id, fields in bind.execute(sa.text("SELECT id, fields FROM request_types WHERE name = 'Mission money'")).fetchall():
        fields = list(fields or [])
        keys = [f.get("key") for f in fields]
        if not {"dates", "days_of_allowance", "amount_requested"} <= set(keys) or "total_amount" in keys:
            continue
        amount = next(f for f in fields if f["key"] == "amount_requested")
        if amount.get("label") != "Amount requested" or amount.get("kind") != "money":
            continue
        for f in fields:
            if f["key"] == "days_of_allowance" and f.get("kind") == "number":
                f["days_of"] = "dates"
                f["help"] = "Filled from the dates (first and last day count). Lower it if fewer days are paid."
        amount["label"] = "Daily allowance"
        fields.insert(keys.index("amount_requested") + 1, {
            "key": "total_amount", "label": "Total amount", "kind": "money", "required": False, "currency": amount.get("currency", "RWF"),
            "help": "Days of allowance x daily allowance, worked out for you.", "total_of": ["days_of_allowance", "amount_requested"]})
        bind.execute(sa.text("UPDATE request_types SET fields = CAST(:f AS jsonb) WHERE id = :id"),
                     {"f": json.dumps(fields), "id": type_id})


def downgrade() -> None:
    pass
