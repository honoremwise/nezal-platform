"""The business's own data, and getting started.

Export: everything in its books as CSV files in one ZIP (the right to take one's data elsewhere): accounts, contacts,
products, invoices and bills with their lines, payments, journals with their lines, bank statement lines, orders, stock
movements, fixed assets, budgets, exchange rates, approvals and the history. Owners and administrators only.

Getting started: the steps a new business takes, each ticked when the books show it done.
"""

import csv
import io
import zipfile
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import (
    Account, ApprovalRule, Approval, AuditEntry, BankFeed, BankLine, Bill, BillLine, Budget, Business, Contact, ExchangeRate,
    FixedAsset, Invoice, InvoiceLine, Item, Journal, JournalLine, Order, OrderLine, Payment, StockMove, TaxRate,
    Bin, Bom, BomLine, ItemStock, Location, ProductionOrder, ServiceContract, ServiceItem, ServiceOrder, ServiceOrderLine, Webhook,
)
from ..service import audit, problem, today
from .api import tenant_db, who

router = APIRouter(prefix="/api")
TABLES = [("accounts", Account), ("tax_rates", TaxRate), ("contacts", Contact), ("items", Item), ("invoices", Invoice),
          ("invoice_lines", InvoiceLine), ("bills", Bill), ("bill_lines", BillLine), ("payments", Payment), ("journals", Journal),
          ("journal_lines", JournalLine), ("bank_lines", BankLine), ("orders", Order), ("order_lines", OrderLine),
          ("stock_moves", StockMove), ("fixed_assets", FixedAsset), ("budgets", Budget), ("exchange_rates", ExchangeRate),
          ("approval_rules", ApprovalRule), ("approvals", Approval), ("locations", Location), ("bins", Bin), ("item_stock", ItemStock),
          ("boms", Bom), ("bom_lines", BomLine), ("production_orders", ProductionOrder), ("service_items", ServiceItem),
          ("service_contracts", ServiceContract), ("service_orders", ServiceOrder), ("service_order_lines", ServiceOrderLine),
          ("webhooks", Webhook), ("history", AuditEntry)]
SECRET = {"secret_hash", "secret"}  # never exported


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return format(v, "f")
    if isinstance(v, (dict, list)):
        import json

        return json.dumps(v, ensure_ascii=False, default=str)
    return str(v)


@router.get("/export.zip")
def export_all(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    if person.role not in ("owner", "admin"):
        raise problem(403, "owners_only")
    b = db.get(Business, person.org_id)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", f"{b.name}: the books in Nezal Finance, exported on {today().isoformat()} by {who(person)}.\n"
                                 f"Amounts are whole {b.currency} (documents in another currency: in that currency, with their rate).\n"
                                 "One CSV file per list; ids link the files to one another (invoice_lines.invoice_id = invoices.id...).\n")
        for name, model in TABLES:
            cols = [c.key for c in inspect(model).columns if c.key not in SECRET]
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(cols)
            org_col = getattr(model, "org_id", None)
            q = select(model) if org_col is None else select(model).where(org_col == person.org_id)
            for row in db.scalars(q):
                w.writerow([_cell(getattr(row, c)) for c in cols])
            z.writestr(f"{name}.csv", "﻿" + buf.getvalue())
    audit(db, person.org_id, person.email, who(person), "data.exported", b.name)
    db.commit()
    return Response(out.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="nezal-finance-{b.slug}-{today().isoformat()}.zip"'})


@router.get("/onboarding")
def onboarding(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The first steps, ticked when done; done: all of them."""
    org = person.org_id
    b = db.get(Business, org)

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(model.org_id == org, *where)) or 0

    banks = db.scalars(select(Account).where(Account.org_id == org, Account.detail.in_(("bank", "cash")))).all()
    steps = [
        {"key": "company", "done": bool(b.tin and b.address), "link": "/settings"},
        {"key": "bank", "done": any(a.bank_number for a in banks) or count(BankFeed) > 0 or count(BankLine) > 0, "link": "/banking"},
        {"key": "opening", "done": count(Journal, Journal.source == "opening") > 0, "link": "/import"},
        {"key": "contacts", "done": count(Contact) > 0, "link": "/customers"},
        {"key": "items", "done": count(Item) > 0, "link": "/settings"},
        {"key": "invoice", "done": count(Invoice, Invoice.status != "draft") > 0, "link": "/invoices/new"},
        {"key": "reconcile", "done": count(BankLine, BankLine.status == "matched") > 0, "link": "/banking"},
    ]
    return {"steps": steps, "done": all(s["done"] for s in steps), "count": sum(s["done"] for s in steps), "of": len(steps)}
