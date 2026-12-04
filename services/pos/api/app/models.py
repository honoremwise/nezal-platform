"""POS data. Every business's rows carry its Nezal organization id (org_id).

Row-level security in PostgreSQL makes each request see only its own business's rows,
in addition to the org_id filter every query adds.
"""

import uuid
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    TypeDecorator,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import false, true
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# Tables that hold one business's data, protected by row-level security.
TENANT_TABLES = ("businesses", "branches", "categories", "products", "lots", "stock_operations", "stock_movements",
                 "suppliers", "purchase_orders", "purchase_order_lines", "shifts", "sales", "sale_lines",
                 "sale_payments", "sale_discounts", "coupons", "coupon_targets", "product_shelves",
                 "riders", "deliveries", "delivery_events", "credit_notes", "credit_note_lines",
                 "customers", "customer_payments", "product_packs", "product_prices", "held_baskets",
                 "insurers", "insurer_products", "insurance_claims", "claim_sales",
                 "dining_tables", "bills", "bill_items", "kitchen_tickets", "recipe_lines")
DELIVERY_STATUSES = ("waiting", "on_the_way", "delivered", "failed")
PAYMENT_METHODS = ("cash", "momo", "card", "account", "insurance")  # account: the customer pays later
COUPON_KINDS = ("percent", "amount", "buy_get")

# Rwanda VAT classes (RRA): A exempt, B standard 18%, C zero-rated exports, D non-VAT.
VAT_CLASSES = ("A", "B", "C", "D")
VAT_RATES = {"A": 0, "B": 18, "C": 0, "D": 0}  # percent
UNITS = ("piece", "box", "pack", "bottle", "kg", "g", "l", "ml", "m", "service")
# Counted, never split: quantities in these units are whole numbers.
WHOLE_UNITS = ("piece", "box", "pack", "bottle", "service")
STOCK_KINDS = ("receive", "adjust", "transfer", "count", "sale", "return")
ADJUST_REASONS = ("damaged", "expired", "lost", "found", "correction", "other")
PO_STATUSES = ("draft", "ordered", "partly_received", "received", "cancelled")
QUANTITY = Numeric(14, 3)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Timestamps are stored with a time zone and always come back in UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            raise ValueError("naive datetime")
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc) if value is not None else None


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Business(Base):
    """This product's copy of a Nezal organization, refreshed at every sign-in."""

    __tablename__ = "businesses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # the Nezal organization id
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    currency: Mapped[str] = mapped_column(String(3), default="RWF")
    # Shown on receipts. A business that is not VAT registered charges no VAT.
    tin: Mapped[str | None] = mapped_column(String(20))
    vat_registered: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    address: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(32))
    receipt_header: Mapped[str | None] = mapped_column(String(300))
    receipt_footer: Mapped[str | None] = mapped_column(String(300))
    # Business-type modules, switched on in Business details.
    insurance_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    restaurant_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    scale_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Scale barcodes (EAN-13): 2-digit flag starting with this prefix, 5-digit PLU, 5-digit value, check digit.
    scale_prefix: Mapped[str] = mapped_column(String(2), default="2", server_default="2")
    scale_mode: Mapped[str] = mapped_column(String(6), default="weight", server_default="weight")  # weight (g) or price
    # How receipts and A4 invoices look (app/designs.py), and the logo printed on them.
    print_designs: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=sql_text("'{}'::jsonb"))
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    logo_type: Mapped[str | None] = mapped_column(String(10))
    logo_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # The line "Nezal POS: sell, track stock and stay compliant, even offline." at the very bottom of receipts,
    # invoices and reports. Only a company that pays for Nezal POS (not on a trial) may hide it; plan_paid is kept
    # from the Nezal account each time someone signs in.
    plan_paid: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    hide_tagline: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    @property
    def show_tagline(self) -> bool:
        return not (self.plan_paid and self.hide_tagline)


class Branch(Base):
    __tablename__ = "branches"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_branches_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_categories_org_name"),
        CheckConstraint("vat_class IS NULL OR vat_class IN ('A', 'B', 'C', 'D')", name="vat_class_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    # Defaults for products in this category (filled in on new products; can be pushed to existing ones).
    vat_class: Mapped[str | None] = mapped_column(String(1))
    needs_prescription: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("org_id", "sku", name="uq_products_org_sku"),
        UniqueConstraint("org_id", "barcode", name="uq_products_org_barcode"),
        UniqueConstraint("org_id", "plu", name="uq_products_org_plu"),
        CheckConstraint("price >= 0", name="price_not_negative"),
        CheckConstraint("vat_class IN ('A', 'B', 'C', 'D')", name="vat_class_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    sku: Mapped[str] = mapped_column(String(40))
    barcode: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(160))
    unit: Mapped[str] = mapped_column(String(20), default="piece")
    # Selling price in the business's currency, whole amounts: VAT included, unless
    # price_includes_vat is off (then VAT is added on top).
    price: Mapped[int] = mapped_column(Integer, default=0)
    price_includes_vat: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    vat_class: Mapped[str] = mapped_column(String(1), default="B")
    # Selling it needs a prescription (pharmacies); the cashier screen asks for its details.
    needs_prescription: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Batches and expiry dates (medicines, food); off for items like brooms.
    tracks_lots: Mapped[bool] = mapped_column(Boolean, default=False)
    # "Running low" when a branch has this much or less (empty = no alert).
    reorder_level: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    # Weighed items: the scale's PLU number (5 digits) printed in its barcodes.
    plu: Mapped[str | None] = mapped_column(String(5))
    # Restaurants: orders for it go to the kitchen.
    kitchen: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    category: Mapped[Category | None] = relationship()
    shelves: Mapped[list["ProductShelf"]] = relationship(viewonly=True)
    packs: Mapped[list["ProductPack"]] = relationship(viewonly=True, order_by="ProductPack.size")

    def prices(self, price: int | None = None) -> dict[str, int]:
        """What the customer pays, the VAT in it, and what the business keeps (whole amounts).

        `price` replaces the product's own price (a branch price, or a pack's price), entered the
        same way: VAT included or not, as the product says."""
        rate = Decimal(VAT_RATES.get(self.vat_class, 0))
        price = self.price if price is None else price

        def whole(value: Decimal) -> int:  # money rounds half up, never to even
            return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))

        if self.price_includes_vat:
            gross = price
            vat = whole(gross * rate / (100 + rate))
            return {"gross": gross, "vat": vat, "net": gross - vat}
        vat = whole(price * rate / 100)
        return {"gross": price + vat, "vat": vat, "net": price}


class Lot(Base):
    """A batch of one product, with its expiry date (only for products that track batches)."""

    __tablename__ = "lots"
    __table_args__ = (UniqueConstraint("org_id", "product_id", "code", name="uq_lots_org_product_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(60))
    expires_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class StockOperation(Base):
    """One stock action by one person: receiving, an adjustment, a transfer or a count.

    Its id is chosen by the screen before sending, so sending it twice records it once.
    """

    __tablename__ = "stock_operations"
    __table_args__ = (
        CheckConstraint("kind IN ('receive', 'adjust', 'transfer', 'count', 'sale', 'return')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    to_branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    reason: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(String(300))
    # Set when goods are received against a purchase order.
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    # Set for the stock that left with a sale.
    sale_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sales.id"), index=True)
    # Set for goods put back on the shelf by a return.
    credit_note_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("credit_notes.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # the Nezal user
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    movements: Mapped[list["StockMovement"]] = relationship(back_populates="operation", order_by="StockMovement.position")
    branch: Mapped[Branch] = relationship(foreign_keys=[branch_id])
    to_branch: Mapped[Branch | None] = relationship(foreign_keys=[to_branch_id])


class StockMovement(Base):
    """One line of the stock history: + comes in, - goes out. Lines are never changed or deleted;
    quantities on hand are the sum of the lines."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint("quantity <> 0", name="quantity_not_zero"),
        Index("ix_stock_movements_balance", "branch_id", "product_id", "lot_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    operation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stock_operations.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("lots.id"))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    operation: Mapped[StockOperation] = relationship(back_populates="movements")
    branch: Mapped[Branch] = relationship()
    product: Mapped[Product] = relationship()
    lot: Mapped[Lot | None] = relationship()


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_suppliers_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(254))
    tin: Mapped[str | None] = mapped_column(String(20))  # tax number (TIN in Rwanda)
    address: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PurchaseOrder(Base):
    """An order to a supplier, delivered to one branch. Draft -> ordered -> partly received -> received."""

    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("org_id", "seq", name="uq_purchase_orders_org_seq"),
        CheckConstraint(
            "status IN ('draft', 'ordered', 'partly_received', 'received', 'cancelled')", name="status_known"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)  # PO-00001, PO-00002... per business
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suppliers.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    expected_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(300))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_name: Mapped[str] = mapped_column(String(120))
    ordered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    supplier: Mapped[Supplier] = relationship()
    branch: Mapped[Branch] = relationship()
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="PurchaseOrderLine.position"
    )

    @property
    def number(self) -> str:
        return f"PO-{self.seq:05d}"


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_not_negative"),
        CheckConstraint("received >= 0 AND received <= quantity", name="received_within_ordered"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost: Mapped[int] = mapped_column(Integer, default=0)  # whole amounts, the business's currency
    received: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    # Ordered by the pack: quantity and received stay in the product's own unit.
    pack_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("product_packs.id"))
    pack_name: Mapped[str | None] = mapped_column(String(60))
    pack_size: Mapped[Decimal | None] = mapped_column(QUANTITY)
    pack_cost: Mapped[int | None] = mapped_column(Integer)

    order: Mapped[PurchaseOrder] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship()


class Shift(Base):
    """A cashier's working period at one branch: opened with a cash float, closed with a cash count."""

    __tablename__ = "shifts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_name: Mapped[str] = mapped_column(String(120))
    user_email: Mapped[str | None] = mapped_column(String(254))  # tells Nezal HR whose day it was
    opening_float: Mapped[int] = mapped_column(Integer, default=0)
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    expected_cash: Mapped[int | None] = mapped_column(Integer)
    counted_cash: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300))

    branch: Mapped[Branch] = relationship()


class Coupon(Base):
    """A discount: percent or amount off, or buy X get Y free; with a code, or automatic."""

    __tablename__ = "coupons"
    __table_args__ = (
        UniqueConstraint("org_id", "code", name="uq_coupons_org_code"),
        CheckConstraint("kind IN ('percent', 'amount', 'buy_get')", name="kind_known"),
        CheckConstraint("applies_to IN ('all', 'categories', 'products')", name="applies_to_known"),
        CheckConstraint("percent IS NULL OR (percent >= 1 AND percent <= 100)", name="percent_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    code: Mapped[str | None] = mapped_column(String(30))  # upper case; empty for automatic promotions
    kind: Mapped[str] = mapped_column(String(10))
    percent: Mapped[int | None] = mapped_column(Integer)
    amount: Mapped[int | None] = mapped_column(Integer)
    buy_qty: Mapped[int | None] = mapped_column(Integer)
    get_qty: Mapped[int | None] = mapped_column(Integer)
    applies_to: Mapped[str] = mapped_column(String(12), default="all")
    min_spend: Mapped[int] = mapped_column(Integer, default=0)
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    max_uses: Mapped[int | None] = mapped_column(Integer)
    once_per_customer: Mapped[bool] = mapped_column(Boolean, default=False)
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    targets: Mapped[list["CouponTarget"]] = relationship(cascade="all, delete-orphan")


class CouponTarget(Base):
    __tablename__ = "coupon_targets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    coupon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("coupons.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))


class Sale(Base):
    """A receipt. Its id is made by the till, so a sale sent twice is recorded once. Never edited."""

    __tablename__ = "sales"
    __table_args__ = (UniqueConstraint("org_id", "seq", name="uq_sales_org_seq"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)  # receipt number per business
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"), index=True)
    shift_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shifts.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_name: Mapped[str] = mapped_column(String(120))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"), index=True)
    customer_name: Mapped[str | None] = mapped_column(String(120))
    customer_phone: Mapped[str | None] = mapped_column(String(32), index=True)
    delivery_fee: Mapped[int] = mapped_column(Integer, default=0)
    delivery_address: Mapped[str | None] = mapped_column(String(200))
    # Pharmacies: the insurer pays insurer_share, the patient the rest.
    insurer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("insurers.id"), index=True)
    member_number: Mapped[str | None] = mapped_column(String(40))
    member_name: Mapped[str | None] = mapped_column(String(120))
    insurer_share: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Restaurants: the bill this sale paid (all or part of it).
    bill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bills.id"), index=True)
    subtotal: Mapped[int] = mapped_column(Integer)  # lines before discounts
    discount: Mapped[int] = mapped_column(Integer, default=0)
    vat: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer)  # subtotal - discount + delivery fee
    paid: Mapped[int] = mapped_column(Integer)
    change: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    branch: Mapped[Branch] = relationship()
    lines: Mapped[list["SaleLine"]] = relationship(order_by="SaleLine.position", cascade="all")
    payments: Mapped[list["SalePayment"]] = relationship(cascade="all")
    discounts: Mapped[list["SaleDiscount"]] = relationship(cascade="all")

    @property
    def number(self) -> str:
        return f"{self.seq:06d}"


class SaleLine(Base):
    __tablename__ = "sale_lines"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    sale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id"), index=True)
    # Copies at the time of sale: later product changes never alter a receipt.
    name: Mapped[str] = mapped_column(String(160))
    sku: Mapped[str] = mapped_column(String(40))
    unit: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)  # always in the product's own unit (stock, returns, reports)
    # Sold by the pack (e.g. "Box of 10", 10 units): quantity is packs x pack_size.
    pack_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("product_packs.id"))
    pack_name: Mapped[str | None] = mapped_column(String(60))
    pack_size: Mapped[Decimal | None] = mapped_column(QUANTITY)
    unit_price: Mapped[int] = mapped_column(Integer)  # what the customer pays per unit sold (or per pack), VAT included
    vat_class: Mapped[str] = mapped_column(String(1))
    vat_rate: Mapped[int] = mapped_column(Integer)
    gross: Mapped[int] = mapped_column(Integer)  # quantity x unit price
    discount: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer)  # gross - discount
    vat: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[int | None] = mapped_column(Integer)  # last purchase cost, for profit
    prescription_number: Mapped[str | None] = mapped_column(String(60))
    prescriber: Mapped[str | None] = mapped_column(String(120))
    coverage: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # percent the insurer pays
    insurer_share: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class SalePayment(Base):
    __tablename__ = "sale_payments"
    __table_args__ = (
        CheckConstraint("method IN ('cash', 'momo', 'card', 'account', 'insurance')", name="method_known"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    sale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(10))
    amount: Mapped[int] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(60))  # MoMo or card transaction id


class SaleDiscount(Base):
    """A coupon or promotion used on a sale (also how usage limits are counted)."""

    __tablename__ = "sale_discounts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    sale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    coupon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("coupons.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    code: Mapped[str | None] = mapped_column(String(30))
    amount: Mapped[int] = mapped_column(Integer)


class ProductShelf(Base):
    """Where a product is kept at one branch, e.g. "Aisle 3 · Shelf B"."""

    __tablename__ = "product_shelves"
    __table_args__ = (UniqueConstraint("branch_id", "product_id", name="uq_product_shelves_branch_product"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    shelf: Mapped[str] = mapped_column(String(60))

    branch: Mapped[Branch] = relationship()


class Rider(Base):
    """Someone who takes deliveries to customers (no Nezal account needed)."""

    __tablename__ = "riders"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_riders_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Delivery(Base):
    """Taking one sale to the customer: waiting -> on the way -> delivered (or failed, then retried)."""

    __tablename__ = "deliveries"
    __table_args__ = (
        UniqueConstraint("sale_id", name="uq_deliveries_sale_id"),
        CheckConstraint("status IN ('waiting', 'on_the_way', 'delivered', 'failed')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    sale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="waiting", index=True)
    rider_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("riders.id"))
    address: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(String(300))  # e.g. why it failed
    out_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    sale: Mapped[Sale] = relationship()
    rider: Mapped[Rider | None] = relationship()
    events: Mapped[list["DeliveryEvent"]] = relationship(order_by="DeliveryEvent.created_at")


class DeliveryEvent(Base):
    """Each step of a delivery, with who did it. Never changed."""

    __tablename__ = "delivery_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    delivery_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deliveries.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(12))
    rider_name: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(String(300))
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CreditNote(Base):
    """A return: part or all of a receipt given back, with its refund. Receipts are never changed.

    A cashier's return waits for an owner's or administrator's approval; theirs are approved at once.
    """

    __tablename__ = "credit_notes"
    __table_args__ = (
        UniqueConstraint("org_id", "seq", name="uq_credit_notes_org_seq"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status_known"),
        CheckConstraint("refund_method IN ('cash', 'momo', 'card', 'account')", name="refund_method_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # made by the screen
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    sale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.id"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    reason: Mapped[str] = mapped_column(String(200))
    restock: Mapped[bool] = mapped_column(Boolean, default=True)  # back on the shelf, or not (damaged)
    refund_method: Mapped[str] = mapped_column(String(10))
    refund_reference: Mapped[str | None] = mapped_column(String(60))
    total: Mapped[int] = mapped_column(Integer)
    vat: Mapped[int] = mapped_column(Integer)
    requested_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    requested_by_name: Mapped[str] = mapped_column(String(120))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    decided_by_name: Mapped[str | None] = mapped_column(String(120))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    decision_note: Mapped[str | None] = mapped_column(String(200))
    # The shift whose drawer paid a cash refund.
    shift_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shifts.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    sale: Mapped[Sale] = relationship()
    branch: Mapped[Branch] = relationship()
    lines: Mapped[list["CreditNoteLine"]] = relationship(cascade="all")

    @property
    def number(self) -> str:
        return f"CN-{self.seq:06d}"


class CreditNoteLine(Base):
    __tablename__ = "credit_note_lines"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    credit_note_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("credit_notes.id", ondelete="CASCADE"), index=True)
    sale_line_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sale_lines.id"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id"))
    name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    amount: Mapped[int] = mapped_column(Integer)  # refunded, VAT included
    vat: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[int | None] = mapped_column(Integer)


class Customer(Base):
    """A regular customer. With a credit limit above zero they can buy on account and pay later."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("org_id", "phone", name="uq_customers_org_phone"),
        CheckConstraint("credit_limit >= 0", name="credit_limit_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    tin: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(String(200))
    credit_limit: Mapped[int] = mapped_column(Integer, default=0)  # 0: cannot buy on account
    note: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CustomerPayment(Base):
    """Money a customer pays towards what they owe. Never changed."""

    __tablename__ = "customer_payments"
    __table_args__ = (
        CheckConstraint("method IN ('cash', 'momo', 'card')", name="method_known"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # made by the screen
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    shift_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shifts.id"), index=True)  # cash goes in a drawer
    method: Mapped[str] = mapped_column(String(10))
    amount: Mapped[int] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(300))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    branch: Mapped[Branch] = relationship()


class ProductPack(Base):
    """Another way to sell or buy a product, e.g. "Box of 10" = 10 pieces, with its own barcode
    and (optionally) its own price."""

    __tablename__ = "product_packs"
    __table_args__ = (
        UniqueConstraint("org_id", "barcode", name="uq_product_packs_org_barcode"),
        CheckConstraint("size > 0", name="size_positive"),
        CheckConstraint("price IS NULL OR price >= 0", name="price_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    size: Mapped[Decimal] = mapped_column(QUANTITY)  # how many of the product's unit are in one pack
    barcode: Mapped[str | None] = mapped_column(String(64))
    # Entered like the product's price (VAT included or not); empty = size x the unit price.
    price: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ProductPrice(Base):
    """A price from a date: at one branch, or at every branch (branch_id empty).

    The price in force is the one with the latest start date on or before today; on the same
    date, a branch's own price wins over the all-branches one. None in force: the product's price."""

    __tablename__ = "product_prices"
    __table_args__ = (CheckConstraint("price >= 0", name="price_not_negative"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"))
    price: Mapped[int] = mapped_column(Integer)  # entered like the product's price
    starts_on: Mapped[date] = mapped_column(Date)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    branch: Mapped[Branch | None] = relationship()


class HeldBasket(Base):
    """A basket put aside at the till (the customer went to fetch money), to finish later."""

    __tablename__ = "held_baskets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_name: Mapped[str] = mapped_column(String(120))
    label: Mapped[str | None] = mapped_column(String(120))
    basket: Mapped[dict] = mapped_column(JSONB)
    total: Mapped[int] = mapped_column(Integer, default=0)
    items: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- pharmacies: insurance ----------

class Insurer(Base):
    """RSSB, MMI, a private insurer... It pays `coverage` percent of covered medicines."""

    __tablename__ = "insurers"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_insurers_org_name"),
        CheckConstraint("coverage >= 0 AND coverage <= 100", name="coverage_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    coverage: Mapped[int] = mapped_column(Integer, default=85)  # percent, for every product unless set per product
    # Only the products listed for it are covered (True), or every product unless excluded (False).
    listed_only: Mapped[bool] = mapped_column(Boolean, default=False)
    tin: Mapped[str | None] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(32))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class InsurerProduct(Base):
    """An insurer's terms for one product: its own coverage (0 = not covered) and agreed price."""

    __tablename__ = "insurer_products"
    __table_args__ = (
        UniqueConstraint("insurer_id", "product_id", name="uq_insurer_products_insurer_product"),
        CheckConstraint("coverage IS NULL OR (coverage >= 0 AND coverage <= 100)", name="coverage_range"),
        CheckConstraint("tariff IS NULL OR tariff >= 0", name="tariff_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    insurer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("insurers.id", ondelete="CASCADE"))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    coverage: Mapped[int | None] = mapped_column(Integer)  # empty: the insurer's own percent
    tariff: Mapped[int | None] = mapped_column(Integer)  # the insurer's price, entered like the product's price


class InsuranceClaim(Base):
    """Insured sales sent to an insurer for payment: draft -> sent -> paid."""

    __tablename__ = "insurance_claims"
    __table_args__ = (
        UniqueConstraint("org_id", "seq", name="uq_insurance_claims_org_seq"),
        CheckConstraint("status IN ('draft', 'sent', 'paid')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    insurer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("insurers.id"), index=True)
    period_from: Mapped[date] = mapped_column(Date)
    period_to: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(8), default="draft")
    total: Mapped[int] = mapped_column(Integer, default=0)
    paid_amount: Mapped[int | None] = mapped_column(Integer)
    paid_reference: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(300))
    user_name: Mapped[str] = mapped_column(String(120))
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    insurer: Mapped[Insurer] = relationship()

    @property
    def number(self) -> str:
        return f"CL-{self.seq:05d}"


class ClaimSale(Base):
    __tablename__ = "claim_sales"
    __table_args__ = (UniqueConstraint("sale_id", name="uq_claim_sales_sale_id"),)  # a sale is claimed once

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    claim_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("insurance_claims.id", ondelete="CASCADE"), index=True)
    sale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.id"))
    amount: Mapped[int] = mapped_column(Integer)

    sale: Mapped[Sale] = relationship()


# ---------- restaurants ----------

class DiningTable(Base):
    __tablename__ = "dining_tables"
    __table_args__ = (UniqueConstraint("branch_id", "name", name="uq_dining_tables_branch_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(40))
    seats: Mapped[int] = mapped_column(Integer, default=4)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Bill(Base):
    """An open bill (a table's or a take-away's): items are added, sent to the kitchen, then paid,
    all at once or split into several receipts."""

    __tablename__ = "bills"
    __table_args__ = (CheckConstraint("status IN ('open', 'closed', 'cancelled')", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"), index=True)
    table_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dining_tables.id"))
    label: Mapped[str | None] = mapped_column(String(80))
    guests: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    opened_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    opened_by_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    table: Mapped[DiningTable | None] = relationship()
    items: Mapped[list["BillItem"]] = relationship(order_by="BillItem.created_at", cascade="all")


class BillItem(Base):
    __tablename__ = "bill_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("paid_quantity >= 0 AND paid_quantity <= quantity", name="paid_within_quantity"),
        CheckConstraint("status IN ('new', 'sent', 'void')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    bill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id"))
    pack_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("product_packs.id"))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)  # in packs when pack_id is set
    paid_quantity: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    note: Mapped[str | None] = mapped_column(String(120))  # "no onions"
    status: Mapped[str] = mapped_column(String(6), default="new")
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("kitchen_tickets.id"))
    void_reason: Mapped[str | None] = mapped_column(String(120))
    added_by_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    product: Mapped[Product] = relationship()
    pack: Mapped[ProductPack | None] = relationship()


class KitchenTicket(Base):
    """What the kitchen must prepare for one bill, in the order it was sent: new -> ready -> done."""

    __tablename__ = "kitchen_tickets"
    __table_args__ = (
        UniqueConstraint("org_id", "seq", name="uq_kitchen_tickets_org_seq"),
        CheckConstraint("status IN ('new', 'ready', 'done')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    bill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"), index=True)
    status: Mapped[str] = mapped_column(String(6), default="new", index=True)
    user_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    ready_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    bill: Mapped[Bill] = relationship()
    items: Mapped[list[BillItem]] = relationship(viewonly=True)


class RecipeLine(Base):
    """One ingredient of a dish: selling the dish takes these out of stock instead of the dish."""

    __tablename__ = "recipe_lines"
    __table_args__ = (
        UniqueConstraint("product_id", "ingredient_id", name="uq_recipe_lines_product_ingredient"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)  # of the ingredient's unit, per one dish

    ingredient: Mapped[Product] = relationship(foreign_keys=[ingredient_id])


class OutboxEvent(Base):
    """An event for the other Nezal applications, saved with the change it tells about; the events worker sends it.
    Not limited to one business (the worker sends every business's events), and never shown in the app."""

    __tablename__ = "outbox_events"
    __table_args__ = (Index("ix_outbox_events_unsent", "created_at", postgresql_where=sql_text("sent_at IS NULL")),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(60))
    org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ProcessedEvent(Base):
    """An event from another application that was handled: one that arrives again is ignored."""

    __tablename__ = "processed_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(60))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class RevokedAccess(Base):
    """Someone whose access to this POS was taken away in their Nezal account (they left, or the owner removed
    it): refused at once, even with a session still open."""

    __tablename__ = "revoked_access"

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    revoked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

