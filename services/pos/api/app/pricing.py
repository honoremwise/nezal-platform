"""What a basket costs: line prices, automatic promotions, one coupon code, VAT, delivery fee.

All money is whole amounts in the business's currency, rounded half up. Discounts are kept per
line (VAT is worked out on what the customer really pays for each line).
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .models import VAT_RATES, Coupon, Product, ProductPack, ProductPrice, Sale, SaleDiscount

TIMEZONE = ZoneInfo("Africa/Kigali")


def whole(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def today(now: datetime | None = None) -> date:
    return (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE).date()


class PricingProblem(Exception):
    def __init__(self, code: str, field: str | None = None):
        super().__init__(code)
        self.code = code
        self.field = field


def price_in_force(db: Session, product: Product, branch_id: uuid.UUID | None, on: date | None = None) -> int:
    """The product's price today at this branch (entered like the product's price)."""
    on = on or today()
    query = select(ProductPrice.price).where(ProductPrice.product_id == product.id, ProductPrice.starts_on <= on)
    if branch_id is None:
        query = query.where(ProductPrice.branch_id.is_(None))
    else:
        query = query.where(or_(ProductPrice.branch_id == branch_id, ProductPrice.branch_id.is_(None)))
    # Latest date first; on the same date the branch's own price before the all-branches one.
    found = db.scalar(query.order_by(ProductPrice.starts_on.desc(), ProductPrice.branch_id.is_(None),
                                     ProductPrice.created_at.desc()).limit(1))
    return product.price if found is None else found


def unit_gross(product: Product, price: int | None = None, pack: ProductPack | None = None) -> int:
    """What the customer pays for one unit sold (or one pack), VAT included."""
    price = product.price if price is None else price
    if pack is not None:
        price = pack.price if pack.price is not None else whole(Decimal(price) * pack.size)
    return product.prices(price)["gross"]


@dataclass
class Line:
    product: Product
    quantity: Decimal  # in the unit sold: the product's unit, or packs when `pack` is set
    unit_price: int = 0
    gross: int = 0
    discount: int = 0
    taxed: bool = True  # False when the business is not VAT registered
    pack: ProductPack | None = None
    price: int | None = None  # the price in force at the branch (None: the product's price)
    coverage: int = 0  # percent an insurer pays of this line (pharmacies)

    def __post_init__(self):
        self.unit_price = unit_gross(self.product, self.price, self.pack)
        self.gross = whole(self.quantity * self.unit_price)

    @property
    def insurer_share(self) -> int:
        return whole(Decimal(self.total) * self.coverage / 100) if self.coverage else 0

    @property
    def base_quantity(self) -> Decimal:
        """In the product's own unit (what leaves the stock)."""
        return self.quantity * (self.pack.size if self.pack is not None else 1)

    @property
    def left(self) -> int:
        return self.gross - self.discount

    @property
    def total(self) -> int:
        return self.gross - self.discount

    @property
    def vat_rate(self) -> int:
        return VAT_RATES.get(self.product.vat_class, 0) if self.taxed else 0

    @property
    def vat(self) -> int:
        rate = Decimal(self.vat_rate)
        return whole(Decimal(self.total) * rate / (100 + rate)) if rate else 0


@dataclass
class Applied:
    coupon: Coupon
    amount: int


@dataclass
class Basket:
    lines: list[Line]
    delivery_fee: int = 0
    applied: list[Applied] = field(default_factory=list)

    @property
    def subtotal(self) -> int:
        return sum(line.gross for line in self.lines)

    @property
    def discount(self) -> int:
        return sum(line.discount for line in self.lines)

    @property
    def vat(self) -> int:
        return sum(line.vat for line in self.lines)

    @property
    def total(self) -> int:
        return self.subtotal - self.discount + self.delivery_fee

    @property
    def insurer_share(self) -> int:
        return sum(line.insurer_share for line in self.lines)


# ---------- coupons ----------

def _targets(coupon: Coupon) -> tuple[set, set]:
    return ({t.category_id for t in coupon.targets if t.category_id},
            {t.product_id for t in coupon.targets if t.product_id})


def _eligible(coupon: Coupon, line: Line) -> bool:
    if coupon.applies_to == "all":
        return True
    categories, products = _targets(coupon)
    if coupon.applies_to == "categories":
        return line.product.category_id in categories
    return line.product.id in products


def same_phone(value: str | None) -> str:
    """A phone number in one form, to recognise a customer: digits only, Rwandan numbers as 07XXXXXXXX."""
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if digits.startswith("250") and len(digits) == 12:
        return "0" + digits[3:]
    if len(digits) == 9 and digits.startswith("7"):
        return "0" + digits
    return digits


def check_coupon(db: Session, coupon: Coupon, basket: Basket, phone: str | None, on: date,
                 customer_id: uuid.UUID | None = None) -> None:
    """Raises PricingProblem if this coupon cannot be used on this basket."""
    if not coupon.is_active:
        raise PricingProblem("coupon_unknown", "coupon_code")
    if coupon.starts_on and on < coupon.starts_on:
        raise PricingProblem("coupon_not_started", "coupon_code")
    if coupon.ends_on and on > coupon.ends_on:
        raise PricingProblem("coupon_expired", "coupon_code")
    if basket.subtotal < (coupon.min_spend or 0):
        raise PricingProblem("coupon_min_spend", "coupon_code")
    if coupon.max_uses is not None:
        used = db.scalar(select(func.count()).select_from(SaleDiscount).where(SaleDiscount.coupon_id == coupon.id))
        if used >= coupon.max_uses:
            raise PricingProblem("coupon_used_up", "coupon_code")
    if coupon.once_per_customer:
        if not phone:
            raise PricingProblem("coupon_phone_required", "customer_phone")
        # The same number written another way (spaces, +250, 250) is the same customer.
        mine = same_phone(phone)
        used_by = db.execute(
            select(Sale.customer_phone, Sale.customer_id).join(SaleDiscount, SaleDiscount.sale_id == Sale.id)
            .where(SaleDiscount.coupon_id == coupon.id)
        ).all()
        if any(same_phone(p) == mine or (customer_id is not None and c == customer_id) for p, c in used_by):
            raise PricingProblem("coupon_once_per_customer", "coupon_code")


def apply_coupon(coupon: Coupon, basket: Basket) -> int:
    """Take the coupon's discount off the eligible lines; returns the total taken off."""
    lines = [line for line in basket.lines if _eligible(coupon, line) and line.left > 0]
    taken = 0
    if coupon.kind == "percent":
        for line in lines:
            cut = min(line.left, whole(Decimal(line.left) * coupon.percent / 100))
            line.discount += cut
            taken += cut
    elif coupon.kind == "amount":
        pool = sum(line.left for line in lines)
        amount = min(coupon.amount or 0, pool)
        # Share the amount across lines in proportion to their value; the last line takes the rest.
        left = amount
        for i, line in enumerate(lines):
            cut = left if i == len(lines) - 1 else min(line.left, whole(Decimal(amount) * line.left / pool))
            cut = min(cut, line.left)
            line.discount += cut
            left -= cut
            taken += cut
    elif coupon.kind == "buy_get":
        group = (coupon.buy_qty or 0) + (coupon.get_qty or 0)
        for line in lines:
            if group <= 0:
                break
            units = int(line.quantity)  # whole units only
            free = (units // group) * (coupon.get_qty or 0)
            cut = min(line.left, free * line.unit_price)
            line.discount += cut
            taken += cut
    return taken


def price_basket(db: Session, org_id: uuid.UUID, lines: list[Line], code: str | None, phone: str | None,
                 delivery_fee: int = 0, on: date | None = None, customer_id: uuid.UUID | None = None) -> Basket:
    on = on or today()
    basket = Basket(lines=lines, delivery_fee=delivery_fee)
    automatic = db.scalars(
        select(Coupon).where(Coupon.org_id == org_id, Coupon.automatic.is_(True), Coupon.is_active.is_(True))
        .order_by(Coupon.created_at)
    ).all()
    for coupon in automatic:
        try:
            check_coupon(db, coupon, basket, phone, on, customer_id)
        except PricingProblem:
            continue  # a promotion that does not apply is simply skipped
        taken = apply_coupon(coupon, basket)
        if taken:
            basket.applied.append(Applied(coupon, taken))

    code = (code or "").strip().upper()
    if code:
        coupon = db.scalar(select(Coupon).where(Coupon.org_id == org_id, Coupon.code == code))
        if coupon is None:
            raise PricingProblem("coupon_unknown", "coupon_code")
        if any(a.coupon.id == coupon.id for a in basket.applied):
            return basket
        check_coupon(db, coupon, basket, phone, on, customer_id)
        taken = apply_coupon(coupon, basket)
        if not taken:
            raise PricingProblem("coupon_no_items", "coupon_code")
        basket.applied.append(Applied(coupon, taken))
    return basket
