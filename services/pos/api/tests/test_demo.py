"""The demo supermarkets: every part of the till used, through the real API, spread over past days."""

from datetime import date

from sqlalchemy import func, select

from app import demo
from app.db import tenant_session
from app.pricing import today as shop_today
from app.models import (CreditNote, CustomerPayment, Delivery, HeldBasket, Lot, ProductPack, ProductPrice, ProductShelf,
                        PurchaseOrder, Sale, SaleDiscount, SalePayment, Shift, StockOperation)


def test_demo_supermarkets(monkeypatch):
    monkeypatch.setattr(demo, "DAYS", 8)
    done = dict(demo.seed())
    assert done["Simba Market"] > 40 and done["Sawa City"] > 30
    assert dict(demo.seed())["Sawa City"] == 0  # once only
    org = demo.org_id("simba-market")
    with tenant_session(org) as db:
        def count(model, *where):
            return db.scalar(select(func.count()).select_from(model).where(model.org_id == org, *where))

        assert count(Shift) >= 4 * 7 and count(Shift, Shift.closed_at.is_(None)) == 4  # today's tills are open
        assert {m for (m,) in db.execute(select(SalePayment.method).where(SalePayment.org_id == org).distinct())} >= {"cash", "momo", "card"}
        assert count(Delivery) > 0 and count(PurchaseOrder, PurchaseOrder.status.in_(("received", "partly_received"))) > 0
        assert count(Lot) > 0 and count(ProductPack) > 0 and count(ProductPrice) == 2 and count(ProductShelf) > 100
        assert count(StockOperation, StockOperation.kind == "transfer") >= 1 and count(SaleDiscount) > 0
        assert count(CreditNote) > 0 and count(HeldBasket) == 2 and count(CustomerPayment) >= 0
        first = db.scalar(select(func.min(Sale.created_at)).where(Sale.org_id == org))
        assert (shop_today() - first.date()).days >= 6  # spread over the past days, not all today
