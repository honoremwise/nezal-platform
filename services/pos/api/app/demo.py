"""Demo shops for a local machine: two supermarkets with three weeks of trading in every part of the till.

    docker compose exec identity python -m app.cli seed-demo   # first: companies and sign-ins
    docker compose exec pos-api python -m app.cli seed-demo    # then: this

Everything goes through the real API (in this process), so stock, payments, VAT, coupons, shifts, returns and
deliveries add up exactly as they would at a real till. Each simulated day's records are then moved back to that
day's opening hours, so reports and the dashboard show three weeks of history. The numbers are made up.
Company ids match services/identity/app/demo.py.
"""

import random
import time
import uuid
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from . import auth
from .config import get_settings
from .db import tenant_session
from .models import TENANT_TABLES, Sale, SaleLine
from .pricing import today as shop_today
from .routes.signin import remember_business

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")
TIMEZONE_HOURS = 2  # Kigali
DAYS = 21
CSRF = "demo-csrf"

# Categories: name, VAT class (A: exempt, B: 18%).
CATEGORIES = [("Fresh produce", "A"), ("Bakery", "B"), ("Dairy & eggs", "B"), ("Meat & fish", "A"), ("Rice, flour & grains", "B"),
              ("Cooking oil & condiments", "B"), ("Beverages", "B"), ("Beer, wine & spirits", "B"), ("Snacks & sweets", "B"),
              ("Household & cleaning", "B"), ("Personal care", "B"), ("Baby care", "B"), ("Stationery", "B")]

# Products: sku, name, category, unit, price (RWF, VAT included), keeps lots (dated goods), reorder level, scale PLU,
# packs [(name, size, price)].
PRODUCTS = [
    ("FP-001", "Tomatoes", "Fresh produce", "kg", 1_200, False, 20, "101", []),
    ("FP-002", "Onions (red)", "Fresh produce", "kg", 1_000, False, 20, "102", []),
    ("FP-003", "Irish potatoes", "Fresh produce", "kg", 600, False, 50, "103", []),
    ("FP-004", "Sweet bananas", "Fresh produce", "kg", 900, False, 20, "104", []),
    ("FP-005", "Avocados", "Fresh produce", "piece", 300, False, 40, None, []),
    ("FP-006", "Pineapple", "Fresh produce", "piece", 1_500, False, 15, None, []),
    ("FP-007", "Carrots", "Fresh produce", "kg", 800, False, 15, "105", []),
    ("FP-008", "Passion fruit", "Fresh produce", "kg", 2_500, False, 10, "106", []),
    ("BK-001", "White bread loaf 600 g", "Bakery", "piece", 1_300, True, 30, None, []),
    ("BK-002", "Brown bread loaf 600 g", "Bakery", "piece", 1_500, True, 20, None, []),
    ("BK-003", "Croissant", "Bakery", "piece", 600, True, 30, None, []),
    ("BK-004", "Chapati (pack of 5)", "Bakery", "pack", 1_000, True, 20, None, []),
    ("DA-001", "Fresh milk 500 ml", "Dairy & eggs", "piece", 500, True, 60, None, [("Crate of 24", 24, 11_500)]),
    ("DA-002", "Fresh milk 1 l", "Dairy & eggs", "piece", 950, True, 40, None, [("Crate of 12", 12, 11_000)]),
    ("DA-003", "Plain yoghurt 500 ml", "Dairy & eggs", "piece", 1_200, True, 30, None, []),
    ("DA-004", "Strawberry yoghurt 250 ml", "Dairy & eggs", "piece", 700, True, 30, None, []),
    ("DA-005", "Butter 250 g", "Dairy & eggs", "piece", 3_500, True, 15, None, []),
    ("DA-006", "Eggs (tray of 30)", "Dairy & eggs", "box", 4_800, True, 20, None, []),
    ("DA-007", "Cheddar cheese 200 g", "Dairy & eggs", "piece", 4_500, True, 10, None, []),
    ("MF-001", "Beef (steak)", "Meat & fish", "kg", 7_500, False, 10, "201", []),
    ("MF-002", "Beef (with bones)", "Meat & fish", "kg", 5_000, False, 10, "202", []),
    ("MF-003", "Whole chicken", "Meat & fish", "piece", 7_000, True, 10, None, []),
    ("MF-004", "Tilapia (fresh)", "Meat & fish", "kg", 6_000, False, 8, "203", []),
    ("MF-005", "Goat meat", "Meat & fish", "kg", 7_000, False, 8, "204", []),
    ("RG-001", "Rice (long grain) 5 kg", "Rice, flour & grains", "pack", 7_500, False, 20, None, []),
    ("RG-002", "Rice (basmati) 2 kg", "Rice, flour & grains", "pack", 5_500, False, 15, None, []),
    ("RG-003", "Maize flour 2 kg", "Rice, flour & grains", "pack", 2_200, False, 25, None, [("Bale of 10", 10, 21_000)]),
    ("RG-004", "Wheat flour 2 kg", "Rice, flour & grains", "pack", 2_600, False, 20, None, []),
    ("RG-005", "Dry beans 1 kg", "Rice, flour & grains", "pack", 1_400, False, 30, None, []),
    ("RG-006", "Spaghetti 500 g", "Rice, flour & grains", "pack", 900, False, 30, None, [("Carton of 20", 20, 17_000)]),
    ("RG-007", "Sugar 1 kg", "Rice, flour & grains", "pack", 1_600, False, 40, None, [("Bale of 10", 10, 15_500)]),
    ("CO-001", "Sunflower oil 3 l", "Cooking oil & condiments", "bottle", 8_500, False, 15, None, []),
    ("CO-002", "Vegetable oil 1 l", "Cooking oil & condiments", "bottle", 3_000, False, 25, None, [("Carton of 12", 12, 34_000)]),
    ("CO-003", "Salt 1 kg", "Cooking oil & condiments", "pack", 500, False, 30, None, []),
    ("CO-004", "Chilli oil 100 ml", "Cooking oil & condiments", "bottle", 1_800, False, 20, None, []),
    ("CO-005", "Tomato paste 400 g", "Cooking oil & condiments", "piece", 1_300, False, 20, None, []),
    ("CO-006", "Black tea 100 bags", "Cooking oil & condiments", "box", 2_500, False, 20, None, []),
    ("CO-007", "Instant coffee 100 g", "Cooking oil & condiments", "piece", 4_000, False, 10, None, []),
    ("BV-001", "Mineral water 500 ml", "Beverages", "bottle", 300, False, 120, None, [("Pack of 12", 12, 3_300)]),
    ("BV-002", "Mineral water 1.5 l", "Beverages", "bottle", 600, False, 60, None, [("Pack of 6", 6, 3_300)]),
    ("BV-003", "Cola 500 ml", "Beverages", "bottle", 600, False, 72, None, [("Crate of 24", 24, 13_500)]),
    ("BV-004", "Orange soda 500 ml", "Beverages", "bottle", 600, False, 48, None, [("Crate of 24", 24, 13_500)]),
    ("BV-005", "Passion juice 1 l", "Beverages", "bottle", 2_000, True, 20, None, []),
    ("BV-006", "Energy drink 250 ml", "Beverages", "piece", 1_200, False, 24, None, []),
    ("AL-001", "Lager beer 500 ml", "Beer, wine & spirits", "bottle", 1_000, False, 72, None, [("Crate of 20", 20, 19_000)]),
    ("AL-002", "Premium lager 330 ml", "Beer, wine & spirits", "bottle", 1_200, False, 48, None, [("Crate of 24", 24, 27_500)]),
    ("AL-003", "Red wine 750 ml", "Beer, wine & spirits", "bottle", 12_000, False, 10, None, []),
    ("AL-004", "Banana wine 750 ml", "Beer, wine & spirits", "bottle", 4_500, False, 10, None, []),
    ("SN-001", "Biscuits 200 g", "Snacks & sweets", "pack", 800, False, 40, None, []),
    ("SN-002", "Potato crisps 150 g", "Snacks & sweets", "pack", 1_500, False, 30, None, []),
    ("SN-003", "Roasted peanuts 250 g", "Snacks & sweets", "pack", 1_000, False, 30, None, []),
    ("SN-004", "Milk chocolate 100 g", "Snacks & sweets", "piece", 2_200, False, 20, None, []),
    ("SN-005", "Chewing gum", "Snacks & sweets", "pack", 300, False, 50, None, []),
    ("HC-001", "Laundry bar soap", "Household & cleaning", "piece", 900, False, 40, None, [("Carton of 25", 25, 21_000)]),
    ("HC-002", "Washing powder 1 kg", "Household & cleaning", "pack", 2_800, False, 20, None, []),
    ("HC-003", "Dishwashing liquid 750 ml", "Household & cleaning", "bottle", 2_000, False, 20, None, []),
    ("HC-004", "Toilet paper (10 rolls)", "Household & cleaning", "pack", 4_500, False, 20, None, []),
    ("HC-005", "Bleach 1 l", "Household & cleaning", "bottle", 1_800, False, 15, None, []),
    ("HC-006", "Charcoal bag (small)", "Household & cleaning", "pack", 3_500, False, 15, None, []),
    ("PC-001", "Toothpaste 100 ml", "Personal care", "piece", 1_800, False, 30, None, []),
    ("PC-002", "Bath soap 175 g", "Personal care", "piece", 1_000, False, 40, None, []),
    ("PC-003", "Body lotion 400 ml", "Personal care", "bottle", 4_500, False, 15, None, []),
    ("PC-004", "Petroleum jelly 250 ml", "Personal care", "piece", 2_000, False, 15, None, []),
    ("PC-005", "Sanitary pads (pack of 10)", "Personal care", "pack", 1_500, False, 30, None, []),
    ("BC-001", "Baby diapers size 3 (40)", "Baby care", "pack", 13_500, False, 10, None, []),
    ("BC-002", "Baby wipes (80)", "Baby care", "pack", 3_000, False, 15, None, []),
    ("BC-003", "Infant formula 400 g", "Baby care", "piece", 9_500, True, 8, None, []),
    ("ST-001", "Exercise book 96 pages", "Stationery", "piece", 400, False, 60, None, [("Dozen", 12, 4_400)]),
    ("ST-002", "Ballpoint pens (pack of 10)", "Stationery", "pack", 1_500, False, 20, None, []),
]

SUPPLIERS = [("Hills Dairy Distributors", "Dairy & eggs"), ("Kigali Fresh Farms Cooperative", "Fresh produce"),
             ("Great Lakes Beverages Ltd", "Beverages"), ("Nyabugogo Wholesale Traders", "Rice, flour & grains"),
             ("Virunga Meat & Fish Suppliers", "Meat & fish"), ("CleanHome East Africa", "Household & cleaning"),
             ("Ubuzima Personal Care Ltd", "Personal care"), ("Akagera Bakery Supplies", "Bakery")]
CUSTOMERS = [("Hotel des Mille Collines Catering", True), ("Green Hills Academy Kitchen", True), ("Kigali Heights Offices", True),
             ("Ineza Guest House", True), ("Jean Bosco Habimana", False), ("Claudine Mukamana", False), ("Eric Mugisha", False),
             ("Divine Uwase", False), ("Patrick Ndayisaba", False), ("Grace Ingabire", False), ("Olivier Nshimiyimana", False),
             ("Sandrine Umutoni", False)]
RIDERS = ["Emmanuel Hakizimana", "Didier Rukundo", "Felix Gatete"]

SHOPS = {
    "simba-market": {
        "name": "Simba Market", "tin": "102345678", "phone": "0788300100", "address": "KN 4 Ave, Kigali",
        "branches": [("Simba – City Centre", "KN 4 Ave, Nyarugenge"), ("Simba – Kimironko", "KG 11 Ave, Gasabo"),
                     ("Simba – Kicukiro Centre", "KK 15 Rd, Kicukiro"), ("Simba – Gacuriro", "KG 9 Ave, Gasabo")],
        "staff": {"owner": "Theogene Bizimana", "shop-manager": "Christine Uwera", "cashier": "David Manzi"},
        "cashiers": ["David Manzi", "Vestine Uwizeyimana", "Bosco Ntawukuriryayo", "Aline Mukeshimana"],
        "sales_per_day": (10, 16),
    },
    "sawa-city": {
        "name": "Sawa City", "tin": "103456789", "phone": "0788400200", "address": "Sonatubes, Kicukiro",
        "branches": [("Sawa City – Sonatubes", "KK 3 Rd, Kicukiro"), ("Sawa City – Gisozi", "KG 14 Ave, Gasabo"),
                     ("Sawa City – Remera", "KG 17 Ave, Gasabo")],
        "staff": {"owner": "Celestin Kayitare", "shop-manager": "Jeannette Uwamahoro", "cashier": "Fabrice Iradukunda"},
        "cashiers": ["Fabrice Iradukunda", "Nadine Mutoni", "Thierry Habineza"],
        "sales_per_day": (8, 14),
    },
}


def org_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, slug)


def _ean13(n: int) -> str:
    """An in-store barcode (prefix 20, kept for a shop's own numbering) with a correct check digit."""
    body = f"20{n:010d}"
    check = (10 - sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body)) % 10) % 10
    return body + str(check)


class Till:
    """Someone signed in to the shop's POS address, calling the API as the screens do."""

    def __init__(self, shop: dict, slug: str, name: str, role: str = "member", app_role: str = "staff"):
        from .main import app

        s = get_settings()
        self.person = auth.Person(user_id=uuid.uuid5(DEMO_NAMESPACE, f"{slug}:{name}"), org_id=org_id(slug), org_slug=slug,
                                  org_name=shop["name"], role=role, name=name, email=f"{name.split()[0].lower()}@{slug}.demo.rw",
                                  locale="en", expires=int(time.time()) + 24 * 3600, app_role=app_role, my_apps=["pos", "hr"])
        self.client = TestClient(app, base_url=f"http://pos.{slug}.{s.base_domain}")
        self.client.cookies.set(auth.SESSION_COOKIE, auth.pack_session(self.person))
        self.client.cookies.set(auth.CSRF_COOKIE, CSRF)
        self.client.headers["X-CSRF-Token"] = CSRF

    def call(self, method: str, path: str, data=None, ok=(200, 201)):
        r = self.client.request(method, path, json=data)
        if r.status_code not in ok:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else None

    def tried(self, method: str, path: str, data=None):
        """For things a real till may refuse (not enough stock, over the credit limit): None when refused."""
        r = self.client.request(method, path, json=data)
        return r.json() if r.status_code in (200, 201) else None


class Clock:
    """Moves what one simulated day wrote back to that day's opening hours (07:30-21:00 Kigali), in order."""

    def __init__(self, org: uuid.UUID):
        self.org = org
        self.engine = create_engine(get_settings().database_url)  # the owner: may correct the times
        with self.engine.connect() as conn:
            self.columns = [(t, c) for t, c in conn.execute(text(
                "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public' "
                "AND data_type = 'timestamp with time zone'")) if t in TENANT_TABLES and t != "businesses"]

    def now(self) -> datetime:
        with self.engine.connect() as conn:
            return conn.execute(text("SELECT clock_timestamp()")).scalar()

    def move(self, started: datetime, day: date, opening_hour: float = 7.5, hours: float = 13.5) -> None:
        ended = self.now()
        span = max((ended - started).total_seconds(), 1.0)
        base = datetime(day.year, day.month, day.day) - timedelta(hours=TIMEZONE_HOURS) + timedelta(hours=opening_hour)
        latest = datetime.utcnow() - timedelta(minutes=5)
        hours = min(hours, max(0.2, (latest - base).total_seconds() / 3600)) if base + timedelta(hours=hours) > latest else hours
        scale = hours * 3600 / span
        with self.engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.org_id', :org, true)"), {"org": str(self.org)})
            for table, column in self.columns:
                conn.execute(text(
                    f'UPDATE "{table}" SET "{column}" = (:base AT TIME ZONE \'UTC\') + ("{column}" - :started) * :scale '
                    f'WHERE org_id = :org AND "{column}" >= :started AND "{column}" <= :ended'),
                    {"base": base, "started": started, "ended": ended, "scale": scale, "org": str(self.org)})

    def close(self) -> None:
        self.engine.dispose()


def seed() -> list[tuple[str, int]]:
    """Each demo supermarket that has no sales yet gets its catalogue and three weeks of trading. Returns (shop, sales)."""
    done = []
    for slug, shop in SHOPS.items():
        org = org_id(slug)
        owner = Till(shop, slug, shop["staff"]["owner"], role="owner")
        remember_business(owner.person)
        with tenant_session(org) as db:
            if db.scalar(select(func.count()).select_from(Sale).where(Sale.org_id == org)):
                done.append((shop["name"], 0))
                continue
        done.append((shop["name"], _shop(slug, shop, owner)))
    return done


def _shop(slug: str, shop: dict, owner: Till) -> int:
    rnd = random.Random(slug)  # the same demo every time
    org = org_id(slug)
    clock = Clock(org)
    manager = Till(shop, slug, shop["staff"]["shop-manager"], app_role="manager")
    today = shop_today()  # the shop's day (Kigali), not the server's: they differ around midnight
    first_day = today - timedelta(days=DAYS - 1)
    started = clock.now()

    # ---- the shop, its branches, catalogue, suppliers, customers, riders, coupons ----
    owner.call("PUT", "/api/business", {
        "tin": shop["tin"], "vat_registered": True, "address": shop["address"], "phone": shop["phone"],
        "receipt_header": f"{shop['name']}\nTIN {shop['tin']} · {shop['phone']}", "receipt_footer": "Murakoze! Thank you for shopping with us.",
        "scale_enabled": True, "scale_prefix": "2", "scale_mode": "weight"})
    branches = owner.call("GET", "/api/branches")
    first = branches[0]
    owner.call("PATCH", f"/api/branches/{first['id']}", {"name": shop["branches"][0][0], "address": shop["branches"][0][1], "is_active": True})
    branch_ids = [first["id"]] + [owner.call("POST", "/api/branches", {"name": n, "address": a})["id"] for n, a in shop["branches"][1:]]
    categories = {n: owner.call("POST", "/api/categories", {"name": n, "vat_class": v})["id"] for n, v in CATEGORIES}
    vat = dict(CATEGORIES)
    products, packs = {}, {}
    for i, (sku, name, cat, unit, price, lots, reorder, plu, pack_list) in enumerate(PRODUCTS, start=1):
        p = owner.call("POST", "/api/products", {
            "sku": sku, "name": name, "barcode": None if plu else _ean13(int(org.int % 1000) * 1000 + i), "category_id": categories[cat],
            "unit": unit, "price": price, "vat_class": vat[cat], "tracks_lots": lots, "reorder_level": reorder, "plu": plu})
        products[sku] = {**p, "price": price, "unit": unit, "lots": lots}
        for pname, size, pprice in pack_list:
            packs[sku] = owner.call("POST", f"/api/products/{p['id']}/packs", {"name": pname, "size": size, "barcode": None, "price": pprice})
        aisle = 1 + list(dict(CATEGORIES)).index(cat)
        owner.call("PUT", f"/api/products/{p['id']}/shelves", {"shelves": {b: f"Aisle {aisle} · Shelf {'ABCD'[i % 4]}" for b in branch_ids}})
    # Prices: a rise from next week, and one branch's own price.
    owner.call("POST", f"/api/products/{products['RG-007']['id']}/prices", {"price": 1_700, "starts_on": str(today + timedelta(days=7))})
    owner.call("POST", f"/api/products/{products['BV-001']['id']}/prices", {"branch_id": branch_ids[-1], "price": 350,
                                                                          "starts_on": str(today)})
    suppliers = {}
    for k, (name, cat) in enumerate(SUPPLIERS):
        suppliers[cat] = owner.call("POST", "/api/suppliers", {
            "name": name, "phone": f"0788{500_000 + k * 1111:06d}", "email": f"orders@{name.split()[0].lower()}.example.rw",
            "tin": f"10{8_000_000 + k * 137:07d}", "address": "Kigali"})["id"]
    customers = []
    for k, (name, business) in enumerate(CUSTOMERS):
        c = owner.call("POST", "/api/customers", {"name": name, "phone": f"07{8 + k % 2}{1_000_000 + k * 7_771:07d}",
                                                  "tin": f"11{1_000_000 + k:07d}" if business else None,
                                                  "credit_limit": 1_500_000 if business else 0,
                                                  "address": "Kigali" if business else None,
                                                  "note": "Pays at the end of the month" if business else None})
        customers.append((c["id"], business))
    riders = [owner.call("POST", "/api/riders", {"name": n, "phone": f"0789{200_000 + k * 333:06d}"})["id"] for k, n in enumerate(RIDERS)]
    owner.call("POST", "/api/coupons", {"name": "Welcome 10%", "code": "KARIBU10", "kind": "percent", "percent": 10, "applies_to": "all",
                                        "min_spend": 10_000, "once_per_customer": True})
    owner.call("POST", "/api/coupons", {"name": "5,000 off a 50,000 basket", "code": "WEEKEND5000", "kind": "amount", "amount": 5_000,
                                        "min_spend": 50_000, "starts_on": str(first_day), "ends_on": str(today + timedelta(days=30))})
    owner.call("POST", "/api/coupons", {"name": "Water: buy 2, get 1 free", "automatic": True, "kind": "buy_get", "buy_qty": 2, "get_qty": 1,
                                        "applies_to": "products", "product_ids": [products["BV-002"]["id"]]})
    owner.call("POST", "/api/coupons", {"name": "Back to school 15% on stationery", "code": "SCHOOL15", "kind": "percent", "percent": 15,
                                        "applies_to": "categories", "category_ids": [categories["Stationery"]],
                                        "starts_on": str(first_day), "ends_on": str(first_day + timedelta(days=10)), "is_active": True})

    # ---- opening stock in every branch ----
    for b in branch_ids:
        lines = []
        for sku, p in products.items():
            qty = 150 if p["unit"] == "kg" else 300  # enough for three weeks, with the twice-weekly orders
            lines.append({"product_id": p["id"], "quantity": qty, "lot_code": f"OPEN-{sku}" if p["lots"] else None,
                          "expires_on": str(max(first_day, today) + timedelta(days=40)) if p["lots"] else None})
        manager.call("POST", "/api/stock/receive", {"id": str(uuid.uuid4()), "branch_id": b, "lines": lines, "note": "Opening stock"})
    clock.move(started, first_day - timedelta(days=1), 8, 9)

    cashiers = [Till(shop, slug, n) for n in shop["cashiers"]]
    by_cat: dict[str, list[str]] = {}
    for sku, name, cat, *_ in PRODUCTS:
        by_cat.setdefault(cat, []).append(sku)
    sales_made, order_no = 0, 0
    for d in range(DAYS):
        day = first_day + timedelta(days=d)
        started = clock.now()
        weekend = day.weekday() >= 5
        for bi, b in enumerate(branch_ids):
            till = cashiers[bi % len(cashiers)]
            shift = till.call("POST", "/api/shifts/open", {"branch_id": b, "opening_float": 50_000})
            low, high = shop["sales_per_day"]
            for _ in range(rnd.randint(low, high) + (4 if weekend else 0) - (3 if bi else 0)):
                sales_made += _sale(rnd, till, b, products, packs, customers, by_cat, day, today) is not None
            # A basket put aside on today's tills.
            if day == today and bi < 2:
                lines = [{"product_id": products[s]["id"], "quantity": 1} for s in rnd.sample(list(products), 3)]
                till.tried("POST", "/api/held", {"branch_id": b, "lines": lines, "label": rnd.choice(["Customer gone to the ATM", "Waiting for her husband"])})
            # A return now and then, decided by the manager.
            if rnd.random() < 0.3:
                _return(rnd, till, manager, org, b)
            if day != today:  # today's shifts stay open, as at a real shop at this hour
                summary = till.call("GET", f"/api/shifts/current?branch_id={b}") or {}
                expected = summary.get("expected_cash")
                counted = (expected or 50_000) + rnd.choice([0, 0, 0, -500, 500, -1_000])
                till.call("POST", f"/api/shifts/{shift['id']}/close", {"counted_cash": max(counted, 0),
                                                                       "note": None if counted == expected else "Small difference at the count"})
        # Deliveries of the day: riders take them, most arrive.
        for dl in manager.call("GET", "/api/deliveries") or []:
            if dl.get("status") == "waiting":
                manager.tried("POST", f"/api/deliveries/{dl['id']}", {"rider_id": rnd.choice(riders), "status": "on_the_way"})
                if day != today:
                    if rnd.random() < 0.9:
                        manager.tried("POST", f"/api/deliveries/{dl['id']}", {"status": "delivered"})
                    else:
                        manager.tried("POST", f"/api/deliveries/{dl['id']}", {"status": "failed", "note": "Customer not answering the phone"})
        # Restocking: twice a week an order to a supplier, received two days later; some stock moves and counts.
        if day.weekday() in (0, 3):
            for cat in rnd.sample(list(suppliers), 2):
                b = rnd.choice(branch_ids)
                skus = by_cat[cat]
                order = manager.call("POST", "/api/purchases", {
                    "supplier_id": suppliers[cat], "branch_id": b, "expected_on": str(day + timedelta(days=2)), "note": None,
                    "lines": [{"product_id": products[s]["id"], "quantity": 40 if products[s]["unit"] == "kg" else 60,
                               "unit_cost": int(products[s]["price"] * 0.78)} for s in skus]})
                order_no += 1
                if day <= today - timedelta(days=2) or order_no % 3:
                    manager.call("POST", f"/api/purchases/{order['id']}/order")
                if day <= today - timedelta(days=2):
                    full = manager.call("GET", f"/api/purchases/{order['id']}")
                    lines = []
                    for ln in full["lines"]:
                        sku = next(s for s, p in products.items() if p["id"] == ln["product_id"])
                        qty = float(ln["quantity"]) if rnd.random() < 0.85 else float(ln["quantity"]) / 2
                        lines.append({"line_id": ln["id"], "quantity": qty, "lot_code": f"L{day:%y%m%d}-{sku}" if products[sku]["lots"] else None,
                                      "expires_on": str(max(day, today) + timedelta(days=rnd.choice([10, 20, 45]))) if products[sku]["lots"] else None})
                    manager.call("POST", f"/api/purchases/{order['id']}/receive", {"id": str(uuid.uuid4()), "lines": lines})
        if day.weekday() == 2 and len(branch_ids) > 1:
            sku = rnd.choice(["BV-001", "AL-001", "RG-007", "DA-001"])
            manager.tried("POST", "/api/stock/transfer", {"id": str(uuid.uuid4()), "from_branch_id": branch_ids[0], "to_branch_id": branch_ids[1],
                                                         "lines": [{"product_id": products[sku]["id"], "quantity": 20}], "note": "Weekly top-up"})
        if day.weekday() == 4:
            sku = rnd.choice(["FP-001", "FP-004", "FP-006", "SN-001"])
            manager.tried("POST", "/api/stock/adjust", {"id": str(uuid.uuid4()), "branch_id": rnd.choice(branch_ids),
                                                       "product_id": products[sku]["id"], "quantity": -3, "reason": "damaged",
                                                       "note": "Removed from the shelf"})
        if day.weekday() == 6:
            b = rnd.choice(branch_ids)
            for sku in rnd.sample(["HC-001", "PC-002", "SN-001", "ST-001", "CO-003"], 2):
                stock = manager.tried("GET", f"/api/stock?branch_id={b}") or []
                row = next((r for r in stock if r.get("product_id") == products[sku]["id"]), None)
                if row is not None:
                    manager.tried("POST", "/api/stock/count", {"id": str(uuid.uuid4()), "branch_id": b, "product_id": products[sku]["id"],
                                                              "counted": max(0, float(row.get("quantity", 0)) - rnd.choice([0, 1, 2])),
                                                              "note": "Sunday shelf count"})
        # Business customers pay part of what they owe, by mobile money.
        if day.weekday() == 4:
            for cid, business in customers:
                if business:
                    owed = (manager.tried("GET", f"/api/customers/{cid}") or {}).get("balance", 0)
                    if owed and owed > 10_000:
                        manager.tried("POST", f"/api/customers/{cid}/payments", {"id": str(uuid.uuid4()), "branch_id": branch_ids[0], "method": "momo",
                                                                                "amount": int(owed * 0.6), "reference": f"MP{rnd.randint(10**8, 10**9)}"})
        clock.move(started, day)
    clock.close()
    return sales_made


def _sale(rnd, till: Till, branch: str, products, packs, customers, by_cat, day: date, today: date):
    skus = rnd.sample(list(products), rnd.randint(1, 6))
    lines = []
    for sku in skus:
        p = products[sku]
        if sku in packs and rnd.random() < 0.15:
            lines.append({"product_id": p["id"], "pack_id": packs[sku]["id"], "quantity": 1})
        elif p["unit"] == "kg":
            lines.append({"product_id": p["id"], "quantity": rnd.choice([0.5, 1, 1.25, 2, 2.5])})
        else:
            lines.append({"product_id": p["id"], "quantity": rnd.choice([1, 1, 1, 2, 2, 3, 6])})
    basket = {"branch_id": branch, "lines": lines}
    roll = rnd.random()
    business = [c for c, b in customers if b]
    people = [c for c, b in customers if not b]
    if roll < 0.06:
        basket["customer_id"] = rnd.choice(business)
    elif roll < 0.18:
        basket["customer_id"] = rnd.choice(people)
    if rnd.random() < 0.05:
        basket["coupon_code"] = rnd.choice(["KARIBU10", "WEEKEND5000"])
    if rnd.random() < 0.07:
        basket.update(delivery_fee=1_500, delivery_address=rnd.choice(["KG 7 Ave, Kacyiru", "KK 500 St, Gikondo", "KN 82 St, Kiyovu"]),
                      customer_name=basket.get("customer_name") or rnd.choice(["Yvonne", "Moses", "Ange"]),
                      customer_phone=f"078{rnd.randint(1_000_000, 9_999_999)}")
    quote = till.tried("POST", "/api/sales/quote", basket)
    if quote is None:
        basket.pop("coupon_code", None)
        quote = till.tried("POST", "/api/sales/quote", basket)
        if quote is None:
            return None
    total = quote["total"]
    method = rnd.random()
    if "customer_id" in basket and basket["customer_id"] in business:
        payments = [{"method": "account", "amount": total}]
    elif method < 0.5:
        payments = [{"method": "cash", "amount": -(-total // 1_000) * 1_000 if rnd.random() < 0.7 else total}]
    elif method < 0.85:
        payments = [{"method": "momo", "amount": total, "reference": f"MP{rnd.randint(10**8, 10**9)}"}]
    elif method < 0.95:
        payments = [{"method": "card", "amount": total, "reference": f"POS{rnd.randint(10**5, 10**6)}"}]
    else:
        cash = total // 2
        payments = [{"method": "cash", "amount": cash}, {"method": "momo", "amount": total - cash, "reference": f"MP{rnd.randint(10**8, 10**9)}"}]
    return till.tried("POST", "/api/sales", {**basket, "id": str(uuid.uuid4()), "payments": payments})


def _return(rnd, till: Till, manager: Till, org, branch: str) -> None:
    with tenant_session(org) as db:
        sale = db.scalar(select(Sale).where(Sale.org_id == org, Sale.branch_id == branch).order_by(Sale.seq.desc()).limit(1).offset(rnd.randint(0, 5)))
        if sale is None:
            return
        line = db.scalar(select(SaleLine).where(SaleLine.sale_id == sale.id).limit(1))
        if line is None:
            return
        sale_id, line_id = str(sale.id), str(line.id)
        quantity = float(min(line.quantity, 1))
    cn = till.tried("POST", "/api/returns", {"id": str(uuid.uuid4()), "sale_id": sale_id, "lines": [{"sale_line_id": line_id, "quantity": quantity}],
                                             "reason": rnd.choice(["Expired on the shelf", "Damaged packaging", "Customer changed their mind"]),
                                             "restock": rnd.random() < 0.6, "refund_method": "cash"})
    if cn and cn.get("status") == "pending":
        if rnd.random() < 0.85:
            manager.tried("POST", f"/api/returns/{cn['id']}/approve", {"note": "Checked the item"})
        else:
            manager.tried("POST", f"/api/returns/{cn['id']}/reject", {"note": "Sold more than 7 days ago"})

