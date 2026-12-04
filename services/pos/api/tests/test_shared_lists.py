"""Customers and products kept at the till are shared with Nezal Finance when they change."""

from sqlalchemy import select

from app.db import tenant_session
from app.models import OutboxEvent

from .conftest import client_for


def told(org_id, kind):
    with tenant_session(org_id) as db:
        return [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.kind == kind))]


def test_products_are_shared_with_their_price_without_vat(kasha):
    c = client_for(kasha)
    made = c.post("/api/products", json={"sku": "TEA-500", "name": "Rwanda tea 500 g", "price": 2360, "unit": "pack"})
    assert made.status_code == 201, made.text
    sent = [p for p in told(kasha.id, "pos.product.changed") if p["product_id"] == made.json()["id"]]
    assert sent and sent[-1]["name"] == "Rwanda tea 500 g" and sent[-1]["price"] == 2000 and sent[-1]["vat"] == 18
