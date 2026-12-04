"""Demo books for Sawa City (a supermarket) and Imena Telecom (a mobile network operator), both made up: opening
balances, customers and vendors, six months of invoices and bills (paid, open and late), expenses, a bank statement
to reconcile, and budgets.

Local machine only. Run the account service's seed-demo first: the same organization ids are used.
"""

import random
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from .db import tenant_session
from .models import Account, BankLine, Bill, BillLine, Budget, Business, Contact, Invoice, InvoiceLine, Item, Journal, Payment, TaxRate
from .service import by_key, due_after, line_amount, post, post_bill, post_invoice, settle, starter, tax_on, today, totals

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")
WHO = "Nezal demo"

COMPANIES = {
    "sawa-city": ("Sawa City", "Kigali, KN 5 Rd, Kimironko", "102938475",
                  [("Kigali Hotels Group", "customer", 30), ("Green Hills Academy canteen", "customer", 15),
                   ("Rwanda Events Ltd", "customer", 30), ("Inyange Industries", "vendor", 30), ("Bralirwa", "vendor", 21),
                   ("Kigali Office Supplies Ltd", "vendor", 30), ("REG (electricity)", "vendor", 10), ("MTN Rwanda", "vendor", 10)],
                  [("Catering platter", "product", 85_000, "4000"), ("Gift basket", "product", 45_000, "4000"),
                   ("Bulk groceries delivery", "service", 120_000, "4100")]),
    "imena-telecom": ("Imena Telecom", "Kigali, KG 7 Ave, Kacyiru", "103847562",
                      [("Bank of Kigali", "customer", 30), ("Ministry of ICT", "customer", 45), ("Akagera Lodges", "customer", 30),
                       ("Huawei Rwanda", "vendor", 45), ("Liquid Telecom", "vendor", 30), ("REG (electricity)", "vendor", 10),
                       ("Kigali Office Supplies Ltd", "vendor", 30)],
                      [("Corporate internet 100 Mbps (month)", "service", 650_000, "4100"),
                       ("SIM bundle for staff (month)", "service", 240_000, "4100"), ("Router installation", "service", 180_000, "4100")]),
}
BILLS = [("Stock", "1300", 900_000, 2_400_000), ("Rent", "6100", 1_200_000, 1_200_000), ("Electricity and water", "6200", 180_000, 420_000),
         ("Internet and phone", "6300", 90_000, 150_000), ("Office supplies", "6400", 40_000, 160_000)]


def org_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, slug)


def _doc(db, model, line_model, org, contact: Contact, day: date, lines: list[tuple[str, int, int, Account, TaxRate | None]]):
    b = db.scalar(select(Business).where(Business.id == org).with_for_update())
    seq = "invoice_seq" if model is Invoice else "bill_seq"
    setattr(b, seq, getattr(b, seq) + 1)
    d = model(org_id=org, number=getattr(b, seq), contact_id=contact.id, contact=contact, date=day,
              due_date=due_after(day, contact.terms_days), status="open", paid=0, created_by=WHO)
    for i, (text, qty, price, account, rate) in enumerate(lines):
        amount = line_amount(Decimal(qty), price)
        d.lines.append(line_model(org_id=org, position=i, description=text, quantity=Decimal(qty), unit_price=price, account_id=account.id,
                                  tax_rate_id=rate.id if rate else None, amount=amount, tax=tax_on(amount, rate)))
    totals(d)
    db.add(d)
    db.flush()
    (post_invoice if model is Invoice else post_bill)(db, d, WHO)
    return d


def _pay(db, org, d, day: date, bank: Account, amount: int | None = None, ref: str | None = None) -> Payment:
    selling = isinstance(d, Invoice)
    amount = amount or d.total - d.paid
    p = Payment(org_id=org, kind="received" if selling else "made", date=day, contact_id=d.contact_id, invoice_id=d.id if selling else None,
                bill_id=None if selling else d.id, account_id=bank.id, amount=amount, method="bank", reference=ref, created_by=WHO)
    db.add(p)
    db.flush()
    other = by_key(db, org, "receivable" if selling else "payable")
    lines = ([{"account": bank, "debit": amount}, {"account": other, "credit": amount}] if selling
             else [{"account": other, "debit": amount}, {"account": bank, "credit": amount}])
    p.journal_id = post(db, org, day, f"Payment {'for invoice' if selling else 'of bill'} {d.number} · {d.contact.name}", lines, WHO,
                        "payment", p.id, d.contact_id).id
    d.paid += amount
    d.base_paid = (d.base_paid or 0) + amount
    settle(d)
    return p


def seed() -> list[tuple[str, int]]:
    results = []
    now = today()
    for slug, (name, address, tin, contacts, items) in COMPANIES.items():
        oid = org_id(slug)
        rnd = random.Random(f"finance-{slug}")
        with tenant_session(oid) as db:
            b = db.get(Business, oid)
            if b is None:
                b = Business(id=oid, slug=slug, name=name)
                db.add(b)
                db.flush()
            starter(db, oid)
            # Seeded already: its opening balances are there. (Journals from the other applications, such as an HR
            # payroll shared before this ran, do not count.)
            if db.scalar(select(Journal.id).where(Journal.org_id == oid, Journal.source == "opening").limit(1)) is not None:
                extras(db, oid)
                operations(db, oid)
                results.append((name, 0))
                db.commit()
                continue
            b.emails_enabled, b.address, b.tin = False, address, tin
            b.phone, b.email = "+250 788 000 000", f"accounts@{slug}.demo.rw"
            b.invoice_note = "Pay to Bank of Kigali 000400011111 or MoMo Pay 123456. Thank you for your business."
            acc = {a.code: a for a in db.scalars(select(Account).where(Account.org_id == oid))}
            acc["1000"].bank_number = "000400011111"
            vat = db.scalar(select(TaxRate).where(TaxRate.name == "VAT 18%"))
            start = date(now.year, now.month, 1) - timedelta(days=180)
            start = date(start.year, start.month, 1)
            post(db, oid, start - timedelta(days=1), "Opening balances", [
                {"account": acc["1000"], "debit": 18_500_000}, {"account": acc["1050"], "debit": 650_000},
                {"account": acc["1500"], "debit": 12_000_000}, {"account": acc["1300"], "debit": 4_800_000},
                {"account": acc["2500"], "credit": 8_000_000}, {"account": acc["3000"], "credit": 20_000_000},
                {"account": acc["3100"], "credit": 7_950_000}], WHO, "opening")
            people = {}
            for cname, kind, terms in contacts:
                c = Contact(org_id=oid, kind=kind, name=cname, terms_days=terms, is_active=True,
                            email=f"accounts@{cname.split()[0].lower()}.demo.rw", tin=str(rnd.randint(100000000, 199999999)))
                db.add(c)
                people[cname] = c
            for iname, kind, price, code in items:
                db.add(Item(org_id=oid, name=iname, kind=kind, sale_price=price, income_account_id=acc[code].id, tax_rate_id=vat.id, is_active=True))
            db.flush()
            customers = [c for c in people.values() if c.kind == "customer"]
            vendors = [c for c in people.values() if c.kind == "vendor"]
            made = 0
            day = start
            while day <= now:
                # Two or three invoices a week; most paid on time, some late, the newest still open.
                if day.weekday() in (1, 3) or (day.weekday() == 4 and rnd.random() < .5):
                    c = rnd.choice(customers)
                    iname, _k, price, code = rnd.choice(items)
                    inv = _doc(db, Invoice, InvoiceLine, oid, c, day, [(iname, rnd.randint(2, 12), price, acc[code], vat)])
                    made += 1
                    paid_on = inv.due_date - timedelta(days=rnd.randint(-5, 12))
                    if paid_on <= now - timedelta(days=2) and rnd.random() < .85:
                        _pay(db, oid, inv, max(paid_on, inv.date), acc["1000"], ref=f"BK{rnd.randint(100000, 999999)}")
                if day.day == 3:  # the month's bills
                    for text, code, low, high in BILLS:
                        vendor = next((v for v in vendors if text.split()[0] in v.name), None) or rnd.choice(vendors)
                        bill = _doc(db, Bill, BillLine, oid, vendor, day, [(text, 1, rnd.randint(low, high) // 1000 * 1000, acc[code],
                                                                            vat if code != "6100" else None)])
                        bill.reference = f"INV-{rnd.randint(1000, 9999)}"
                        made += 1
                        if day < now - timedelta(days=20):
                            _pay(db, oid, bill, min(bill.due_date, now - timedelta(days=1)), acc["1000"])
                if day.day == 28:  # salaries and bank charges, paid straight from the bank
                    post(db, oid, day, "Salaries of the month", [
                        {"account": acc["6000"], "debit": 2_400_000}, {"account": acc["6010"], "debit": 120_000},
                        {"account": acc["1000"], "credit": 2_520_000}], WHO, "expense")
                    post(db, oid, day, "Bank charges", [{"account": acc["6800"], "debit": 15_000}, {"account": acc["1000"], "credit": 15_000}], WHO, "expense")
                day += timedelta(days=1)
            # A bank statement for the last two weeks: most lines are already in the books, two are not yet.
            from .models import JournalLine

            recent = db.execute(select(JournalLine, Journal).join(Journal, Journal.id == JournalLine.journal_id)
                                .where(JournalLine.account_id == acc["1000"].id, Journal.date >= now - timedelta(days=14))).all()
            for jl, j in recent:
                amount = jl.debit - jl.credit
                db.add(BankLine(org_id=oid, account_id=acc["1000"].id, date=j.date, description=j.memo[:300], amount=amount,
                                fingerprint=uuid.uuid4().hex, status="new"))
            for text, amount in (("SMS banking fee", -2_500), ("Interest received", 14_200)):
                db.add(BankLine(org_id=oid, account_id=acc["1000"].id, date=now - timedelta(days=2), description=text, amount=amount,
                                fingerprint=uuid.uuid4().hex, status="new"))
            # Budgets for this year: sales and the main costs.
            year = now.year if now.month >= b.fiscal_start_month else now.year - 1
            for code, monthly in (("4000", 9_000_000), ("6100", 1_200_000), ("6200", 300_000), ("6000", 2_400_000)):
                db.add(Budget(org_id=oid, year=year, account_id=acc[code].id, amounts=[monthly] * 12))
            db.flush()
            extras(db, oid)
            operations(db, oid)
            db.commit()
            results.append((name, made))
    return results


def extras(db, oid: uuid.UUID) -> None:
    """Stock, orders, an approval rule, a fixed asset, dollar rates and a dollar invoice: once per company."""
    from . import stock
    from .models import ApprovalRule, ExchangeRate, FixedAsset, Order, OrderLine

    if db.scalar(select(Order.id).where(Order.org_id == oid).limit(1)) is not None:
        return
    now = today()
    b = db.scalar(select(Business).where(Business.id == oid).with_for_update())
    contacts = {c.name: c for c in db.scalars(select(Contact).where(Contact.org_id == oid))}
    customers = [c for c in contacts.values() if c.kind in ("customer", "both")]
    vendors = [c for c in contacts.values() if c.kind in ("vendor", "both")]
    opening = by_key(db, oid, "opening")

    # Dollar rates, and a customer invoiced in dollars (still open).
    for days, rate in ((60, "1300"), (1, "1350")):
        db.add(ExchangeRate(org_id=oid, currency="USD", day=now - timedelta(days=days), rate=Decimal(rate), created_by=WHO))
    abroad = Contact(org_id=oid, kind="customer", name="UN Rwanda (USD)" if b.slug != "imena-telecom" else "Liquid Intelligent (USD)",
                     terms_days=30, is_active=True, currency="USD")
    db.add(abroad)
    db.flush()
    b.invoice_seq += 1
    usd = Invoice(org_id=oid, number=b.invoice_seq, contact_id=abroad.id, contact=abroad, date=now - timedelta(days=40),
                  due_date=now - timedelta(days=10), status="open", paid=0, created_by=WHO, currency="USD", rate=Decimal(1300))
    usd.lines.append(InvoiceLine(org_id=oid, position=0, description="Services billed in dollars", quantity=Decimal(1), unit_price=2500,
                                 account_id=by_key(db, oid, "sales").id, amount=2500, tax=0))
    totals(usd)
    db.add(usd)
    db.flush()
    post_invoice(db, usd, WHO)

    # Products kept in stock here: opening stock, a purchase order half received, a quote sent, a sales order.
    made = []
    goods = ((("Rice 25 kg bag", 28_000, 35_000, 40), ("Cooking oil 20 L", 42_000, 52_000, 12)) if b.slug != "imena-telecom"
             else (("4G router", 28_000, 35_000, 40), ("Fibre modem", 42_000, 52_000, 12)))
    for name, cost, price, qty in goods:
        item = Item(org_id=oid, name=name, kind="product", sale_price=price, purchase_price=cost, income_account_id=by_key(db, oid, "sales").id,
                    is_active=True, track_stock=True, on_hand=0, stock_value=0, reorder_level=Decimal(15), sku=name.split()[0].upper()[:6])
        db.add(item)
        db.flush()
        value = cost * qty
        stock.move(db, item, now - timedelta(days=90), "opening", Decimal(qty), value, WHO, None, "Opening stock")
        post(db, oid, now - timedelta(days=90), f"Opening stock · {name}", [{"account": stock.stock_account(db, oid), "debit": value},
                                                                              {"account": opening, "credit": value}], WHO, "stock", item.id)
        made.append(item)
    rice, oil = made
    vendor = vendors[0]
    b.purchase_order_seq += 1
    po = Order(org_id=oid, kind="purchase_order", number=b.purchase_order_seq, contact_id=vendor.id, contact=vendor,
               date=now - timedelta(days=6), due_date=now + timedelta(days=4), status="open", created_by=WHO, subtotal=0, tax=0, total=0)
    po.lines.append(OrderLine(org_id=oid, position=0, item_id=rice.id, description=rice.name, quantity=Decimal(60), unit_price=27_500,
                              amount=60 * 27_500, tax=0, received=0, invoiced=0))
    po.lines.append(OrderLine(org_id=oid, position=1, item_id=oil.id, description=oil.name, quantity=Decimal(20), unit_price=41_000,
                              amount=20 * 41_000, tax=0, received=0, invoiced=0))
    po.subtotal = po.total = sum(x.amount for x in po.lines)
    db.add(po)
    db.flush()
    received = 30 * 27_500
    moved = stock.move(db, rice, now - timedelta(days=2), "receipt", Decimal(30), received, WHO, po.id, "Delivery note 4471")
    po.lines[0].received = Decimal(30)
    po.status = "partial"
    j = post(db, oid, now - timedelta(days=2), f"Goods received · purchase order {po.number} · {vendor.name}",
             [{"account": stock.stock_account(db, oid), "debit": received}, {"account": stock.grni_account(db, oid), "credit": received}],
             WHO, "stock", po.id, vendor.id)
    moved.journal_id = j.id
    for kind, status, contact, lines, days in (("quote", "sent", customers[0], [(rice, 20, 35_000), (oil, 5, 52_000)], 3),
                                               ("sales_order", "open", customers[-1], [(rice, 10, 34_000)], 1)):
        seq = "quote_seq" if kind == "quote" else "sales_order_seq"
        setattr(b, seq, getattr(b, seq) + 1)
        o = Order(org_id=oid, kind=kind, number=getattr(b, seq), contact_id=contact.id, contact=contact, date=now - timedelta(days=days),
                  due_date=now + timedelta(days=14), status=status, created_by=WHO, subtotal=0, tax=0, total=0)
        for i, (it, q, price) in enumerate(lines):
            o.lines.append(OrderLine(org_id=oid, position=i, item_id=it.id, description=it.name, quantity=Decimal(q), unit_price=price,
                                     amount=q * price, tax=0, received=0, invoiced=0))
        o.subtotal = o.total = sum(x.amount for x in o.lines)
        db.add(o)

    # Bills from 2,000,000 up: an administrator, then an owner.
    db.add(ApprovalRule(org_id=oid, kind="bill", min_amount=2_000_000, steps=[{"role": "admin"}, {"role": "owner"}], is_active=True))

    # A delivery van owned before Nezal Finance, depreciated over five years.
    vehicles = db.scalar(select(Account).where(Account.org_id == oid, Account.code == "1510"))
    if vehicles is not None:
        bought = date(now.year - 1, now.month, 1)
        van = FixedAsset(org_id=oid, name="Delivery van", tag="RAE 456 B", asset_account_id=vehicles.id,
                         expense_account_id=db.scalar(select(Account.id).where(Account.org_id == oid, Account.code == "7000")),
                         accumulated_account_id=db.scalar(select(Account.id).where(Account.org_id == oid, Account.code == "1590")),
                         bought_on=bought, starts_on=bought, cost=18_000_000, residual=0, life_months=60, method="straight", rate=0,
                         depreciated=0, status="active", created_by=WHO)
        db.add(van)
        db.flush()
        post(db, oid, bought, "Opening: fixed asset Delivery van", [{"account": vehicles, "debit": 18_000_000},
                                                                     {"account": opening, "credit": 18_000_000}], WHO, "asset", van.id)


def operations(db, oid: uuid.UUID) -> None:
    """A second warehouse with bins, a product made from two others, equipment under a service contract and a
    service order: once per company."""
    from . import stock
    from .models import Bin, Bom, BomLine, Location, ProductionOrder, ServiceContract, ServiceItem, ServiceOrder, ServiceOrderLine

    if db.scalar(select(Bom.id).where(Bom.org_id == oid).limit(1)) is not None:
        return
    now = today()
    b = db.scalar(select(Business).where(Business.id == oid).with_for_update())
    telecom = b.slug == "imena-telecom"
    items = {i.name: i for i in db.scalars(select(Item).where(Item.org_id == oid, Item.track_stock.is_(True)))}
    first, second = (items.get("4G router"), items.get("Fibre modem")) if telecom else (items.get("Rice 25 kg bag"), items.get("Cooking oil 20 L"))
    if first is None or second is None:
        return
    main = stock.default_location(db, oid)
    main.name = "Main store"
    wh = Location(org_id=oid, code="WH2", name="Gikondo warehouse", address="KK 15 Rd, Gikondo, Kigali", is_default=False,
                  uses_bins=True, is_active=True)
    db.add(wh)
    db.flush()
    for code in ("A-01", "A-02", "B-01", "B-02"):
        db.add(Bin(org_id=oid, location_id=wh.id, code=code, is_active=True))
    db.flush()
    # 10 of the first product kept at the warehouse.
    value = stock.take_out(db, first, Decimal(10), now - timedelta(days=4), "transfer", WHO, uuid.uuid4(), "MAIN → WH2/A-01", main)
    stock.move(db, first, now - timedelta(days=4), "transfer", Decimal(10), value, WHO, None, "MAIN → WH2/A-01", wh, "A-01")
    db.info.pop("stock_moves", None)

    # A product made of the two: its bill of materials, and a production order planned.
    kit_name = "Home internet kit" if telecom else "Family food pack"
    kit = Item(org_id=oid, name=kit_name, kind="product", sale_price=95_000 if telecom else 100_000, purchase_price=None,
               income_account_id=by_key(db, oid, "sales").id, is_active=True, track_stock=True, on_hand=0, stock_value=0,
               reorder_level=Decimal(5), sku="KIT")
    db.add(kit)
    db.flush()
    bom = Bom(org_id=oid, item_id=kit.id, output_quantity=Decimal(1), labour_cost=2_000, overhead_cost=1_000, is_active=True,
              notes="Packed at the main store")
    bom.lines.append(BomLine(org_id=oid, position=0, item_id=first.id, quantity=Decimal(1), scrap_percent=Decimal(0)))
    bom.lines.append(BomLine(org_id=oid, position=1, item_id=second.id, quantity=Decimal(1), scrap_percent=Decimal(0)))
    db.add(bom)
    b.production_seq += 1
    db.add(ProductionOrder(org_id=oid, number=b.production_seq, item_id=kit.id, quantity=Decimal(6), location_id=main.id, date=now,
                           due_date=now + timedelta(days=3), status="planned", labour_cost=12_000, overhead_cost=6_000, produced=0,
                           consumed_value=0, output_value=0, created_by=WHO,
                           components=[{"item_id": str(first.id), "name": first.name, "quantity": 6.0},
                                       {"item_id": str(second.id), "name": second.name, "quantity": 6.0}]))

    # A customer's equipment under a monthly service contract, and a repair under way.
    customer = db.scalar(select(Contact).where(Contact.org_id == oid, Contact.kind.in_(("customer", "both")),
                                               Contact.currency.is_(None)).order_by(Contact.name).limit(1))
    if customer is None:
        return
    gear = ServiceItem(org_id=oid, contact_id=customer.id, contact=customer, is_active=True,
                       name="Fibre line, head office" if telecom else "Generator 20 kVA", serial="FL-2231" if telecom else "GEN-7781",
                       warranty_until=now - timedelta(days=30), place="Kacyiru, Kigali")
    db.add(gear)
    db.flush()
    b.service_contract_seq += 1
    start = date(now.year, now.month, 1)
    contract = ServiceContract(org_id=oid, number=b.service_contract_seq, contact_id=customer.id, contact=customer,
                               description="Monthly maintenance", starts=start, period="monthly", price=150_000, next_invoice=start,
                               covers_labour=True, covers_parts=False, item_ids=[str(gear.id)], status="active", created_by=WHO)
    db.add(contract)
    db.flush()
    b.service_order_seq += 1
    so = ServiceOrder(org_id=oid, number=b.service_order_seq, contact_id=customer.id, contact=customer, service_item_id=gear.id,
                      contract_id=contract.id, date=now, due_date=now + timedelta(days=1), status="in_progress", priority="urgent",
                      problem="No signal since this morning" if telecom else "Will not start", assigned_to=f"tech@{b.slug}.demo.rw",
                      covered="contract", created_by=WHO)
    so.lines.append(ServiceOrderLine(org_id=oid, position=0, kind="labour", description="Technician, 2 hours", quantity=Decimal(2),
                                     unit_price=15_000, amount=30_000, tax=0, billable=False))
    so.lines.append(ServiceOrderLine(org_id=oid, position=1, kind="part", item_id=second.id, description=second.name, quantity=Decimal(1),
                                     unit_price=second.sale_price or 0, amount=second.sale_price or 0, tax=0, billable=True))
    db.add(so)
    db.flush()
