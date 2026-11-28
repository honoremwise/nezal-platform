"""/api/attention: the POS bell. What needs someone now, worked out each time (so it is never out of date and
disappears once handled): refunds waiting for approval and products running low or about to expire (managers),
and the cashier's own refunds decided in the last three days."""

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Branch, CreditNote, Lot, Product, StockMovement, utcnow
from ..pricing import today
from .api import tenant_db

router = APIRouter(prefix="/api")


@router.get("/attention")
def attention(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    items: list[dict] = []
    if person.can_manage:
        waiting = db.scalars(select(CreditNote).where(CreditNote.org_id == person.org_id, CreditNote.status == "pending")
                             .order_by(CreditNote.created_at)).all()
        for cn in waiting[:10]:
            items.append({"kind": "refund_waiting", "key": f"cn:{cn.id}", "title": cn.number, "count": None,
                          "detail": f"{cn.requested_by_name} · {cn.total:,}", "link": "/returns", "act": True})
        for branch in db.scalars(select(Branch).where(Branch.org_id == person.org_id, Branch.is_active.is_(True))):
            totals = dict(db.execute(
                select(StockMovement.product_id, func.sum(StockMovement.quantity))
                .where(StockMovement.org_id == person.org_id, StockMovement.branch_id == branch.id)
                .group_by(StockMovement.product_id)).all())
            low = [p for p in db.scalars(select(Product).where(Product.org_id == person.org_id, Product.is_active.is_(True),
                                                               Product.reorder_level.is_not(None)))
                   if totals.get(p.id, 0) <= p.reorder_level]
            if low:
                items.append({"kind": "stock_low", "key": f"low:{branch.id}", "title": branch.name, "count": len(low),
                              "detail": ", ".join(p.name for p in low[:3]) + ("…" if len(low) > 3 else ""),
                              "link": "/stock", "act": True})
            soon = today() + timedelta(days=7)
            expiring = db.scalar(
                select(func.count()).select_from(
                    select(Lot.id).join(StockMovement, StockMovement.lot_id == Lot.id)
                    .where(Lot.org_id == person.org_id, StockMovement.branch_id == branch.id, Lot.expires_on.is_not(None),
                           Lot.expires_on <= soon)
                    .group_by(Lot.id).having(func.sum(StockMovement.quantity) > 0).subquery()))
            if expiring:
                items.append({"kind": "stock_expiring", "key": f"exp:{branch.id}", "title": branch.name, "count": expiring,
                              "detail": None, "link": "/stock", "act": True})
    since = utcnow() - timedelta(days=3)
    for cn in db.scalars(select(CreditNote).where(CreditNote.org_id == person.org_id, CreditNote.requested_by_id == person.user_id,
                                                  CreditNote.status.in_(("approved", "rejected")), CreditNote.decided_at >= since)
                         .order_by(CreditNote.decided_at.desc()).limit(5)):
        items.append({"kind": f"refund_{cn.status}", "key": f"cn:{cn.id}:{cn.status}", "title": cn.number, "count": None,
                      "detail": cn.decided_by_name, "link": "/returns", "act": False})
    return {"items": items, "count": sum(1 for i in items if i["act"])}
