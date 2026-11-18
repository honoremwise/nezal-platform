"""POS data. Every business's rows carry its Nezal organization id (org_id).

Row-level security in PostgreSQL makes each request see only its own business's rows,
in addition to the org_id filter every query adds.
"""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    TypeDecorator,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# Tables that hold one business's data, protected by row-level security.
TENANT_TABLES = ("businesses", "branches", "categories", "products", "lots", "stock_operations", "stock_movements")

# Rwanda VAT classes (RRA): A exempt, B standard 18%, C zero-rated exports, D non-VAT.
VAT_CLASSES = ("A", "B", "C", "D")
UNITS = ("piece", "box", "pack", "bottle", "kg", "g", "l", "ml", "m", "service")
# Counted, never split: quantities in these units are whole numbers.
WHOLE_UNITS = ("piece", "box", "pack", "bottle", "service")
STOCK_KINDS = ("receive", "adjust", "transfer", "count")
ADJUST_REASONS = ("damaged", "expired", "lost", "found", "correction", "other")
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
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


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
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_categories_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("org_id", "sku", name="uq_products_org_sku"),
        UniqueConstraint("org_id", "barcode", name="uq_products_org_barcode"),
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
    # Selling price in the business's currency, whole amounts, VAT included.
    price: Mapped[int] = mapped_column(Integer, default=0)
    vat_class: Mapped[str] = mapped_column(String(1), default="B")
    # Batches and expiry dates (medicines, food); off for items like brooms.
    tracks_lots: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    category: Mapped[Category | None] = relationship()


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
        CheckConstraint("kind IN ('receive', 'adjust', 'transfer', 'count')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    to_branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    reason: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(String(300))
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
