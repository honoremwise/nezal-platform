"""/api: the business's own data. Every query is for the signed-in person's business."""

import csv
import io
import uuid
from decimal import Decimal
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import ValidationError
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..auth import Person, current_person, manager
from ..db import session_for
from ..models import UNITS, VAT_CLASSES, Branch, Business, Category, Product, ProductPack, ProductShelf
from ..pricing import unit_gross

router = APIRouter(prefix="/api")


def tenant_db(person: Person = Depends(current_person)) -> Iterator[Session]:
    yield from session_for(person.org_id)


def problem(status: int, code: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **({"field": field} if field else {})})


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


# Applications with a web address of their own; the others are not open yet.
WEB_APPLICATIONS = ("pos", "hr", "servicedesk", "campus", "tasks", "projects", "finance")


def applications(person: Person) -> list[dict]:
    """The application switcher: the Nezal applications this person may open here, and their addresses."""
    settings = get_settings()
    codes = [c for c in person.my_apps if c in WEB_APPLICATIONS] or [settings.application_code]
    return [{"code": c, "url": f"{settings.public_scheme}://{c}.{person.org_slug}.{settings.base_domain}/",
             "current": c == settings.application_code} for c in codes]


@router.get("/health")
def health():
    """For docker and uptime checks: the API answers and its database too."""
    from sqlalchemy import text

    from ..db import SessionLocal

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001  (any database failure means "not healthy")
        raise HTTPException(status_code=503, detail={"code": "database_unreachable"}) from None
    return {"ok": True}


@router.get("/me")
def me(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    business = db.get(Business, person.org_id)
    return {
        "applications": applications(person),
        "user": {"id": str(person.user_id), "name": person.name, "email": person.email, "locale": person.locale},
        "business": {"id": str(person.org_id), "name": person.org_name, "slug": person.org_slug,
                     "currency": business.currency if business else "RWF",
                     "modules": {"insurance": bool(business and business.insurance_enabled),
                                 "restaurant": bool(business and business.restaurant_enabled),
                                 "scale": bool(business and business.scale_enabled)}},
        "role": person.role,
        "can_manage": person.can_manage,
        "expires": person.expires,
    }


# ---------- branches ----------

class BranchIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    address: str | None = Field(default=None, max_length=200)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _branch(b: Branch) -> dict:
    return {"id": str(b.id), "name": b.name, "address": b.address, "is_active": b.is_active}


@router.get("/branches")
def list_branches(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Branch).where(Branch.org_id == person.org_id).order_by(Branch.name)).all()
    return [_branch(b) for b in rows]


def _get_branch(db: Session, person: Person, branch_id: uuid.UUID) -> Branch:
    branch = db.scalar(select(Branch).where(Branch.id == branch_id, Branch.org_id == person.org_id))
    if branch is None:
        raise problem(404, "not_found")
    return branch


def _name_taken(db: Session, model, person: Person, name: str, exclude=None) -> bool:
    query = select(model.id).where(model.org_id == person.org_id, func.lower(model.name) == name.lower())
    if exclude is not None:
        query = query.where(model.id != exclude)
    return db.scalar(query) is not None


@router.post("/branches", status_code=201)
def create_branch(data: BranchIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _name_taken(db, Branch, person, data.name):
        raise problem(409, "name_taken", "name")
    branch = Branch(org_id=person.org_id, name=data.name, address=_clean(data.address), is_active=data.is_active)
    db.add(branch)
    db.commit()
    return _branch(branch)


@router.patch("/branches/{branch_id}")
def update_branch(branch_id: uuid.UUID, data: BranchIn, person: Person = Depends(manager),
                  db: Session = Depends(tenant_db)):
    branch = _get_branch(db, person, branch_id)
    if _name_taken(db, Branch, person, data.name, exclude=branch.id):
        raise problem(409, "name_taken", "name")
    branch.name, branch.address, branch.is_active = data.name, _clean(data.address), data.is_active
    db.commit()
    return _branch(branch)


# ---------- categories ----------

class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    # Defaults for products in this category: filled in on new ones by the screen.
    vat_class: str | None = None
    needs_prescription: bool = False
    # Also set these on every product already in the category.
    apply_to_products: bool = False

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v

    @field_validator("vat_class")
    @classmethod
    def _vat(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        if v not in VAT_CLASSES:
            raise ValueError("unknown VAT class")
        return v


def _category(c: Category, products: int = 0) -> dict:
    return {"id": str(c.id), "name": c.name, "vat_class": c.vat_class, "needs_prescription": c.needs_prescription,
            "products": products}


def _get_category(db: Session, person: Person, category_id: uuid.UUID) -> Category:
    category = db.scalar(select(Category).where(Category.id == category_id, Category.org_id == person.org_id))
    if category is None:
        raise problem(404, "not_found")
    return category


@router.get("/categories")
def list_categories(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    counts = dict(db.execute(
        select(Product.category_id, func.count()).where(Product.org_id == person.org_id).group_by(Product.category_id)
    ).all())
    rows = db.scalars(select(Category).where(Category.org_id == person.org_id).order_by(Category.name)).all()
    return [_category(c, counts.get(c.id, 0)) for c in rows]


@router.post("/categories", status_code=201)
def create_category(data: CategoryIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _name_taken(db, Category, person, data.name):
        raise problem(409, "name_taken", "name")
    category = Category(org_id=person.org_id, name=data.name, vat_class=data.vat_class,
                        needs_prescription=data.needs_prescription)
    db.add(category)
    db.commit()
    return _category(category)


@router.patch("/categories/{category_id}")
def update_category(category_id: uuid.UUID, data: CategoryIn, person: Person = Depends(manager),
                    db: Session = Depends(tenant_db)):
    category = _get_category(db, person, category_id)
    if _name_taken(db, Category, person, data.name, exclude=category.id):
        raise problem(409, "name_taken", "name")
    category.name, category.vat_class = data.name, data.vat_class
    category.needs_prescription = data.needs_prescription
    changed = 0
    if data.apply_to_products:
        values = {"needs_prescription": data.needs_prescription}
        if data.vat_class is not None:
            values["vat_class"] = data.vat_class
        changed = db.execute(
            update(Product).where(Product.org_id == person.org_id, Product.category_id == category.id).values(**values)
        ).rowcount
    db.commit()
    count = db.scalar(select(func.count()).select_from(Product).where(
        Product.org_id == person.org_id, Product.category_id == category.id))
    return {**_category(category, count), "products_changed": changed}


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    category = _get_category(db, person, category_id)
    if db.scalar(select(Product.id).where(Product.org_id == person.org_id, Product.category_id == category.id).limit(1)):
        raise problem(409, "category_in_use")
    db.delete(category)
    db.commit()


# ---------- products ----------

class ProductIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    barcode: str | None = Field(default=None, max_length=64)
    category_id: uuid.UUID | None = None
    unit: str = "piece"
    price: int = Field(default=0, ge=0, le=1_000_000_000)
    price_includes_vat: bool = True
    vat_class: str = "B"
    needs_prescription: bool = False
    tracks_lots: bool = False
    reorder_level: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    plu: str | None = Field(default=None, pattern=r"^[0-9]{1,5}$")  # weighed items: the scale's PLU
    kitchen: bool = False  # restaurants: orders go to the kitchen
    is_active: bool = True

    @field_validator("sku", "name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v

    @field_validator("unit")
    @classmethod
    def _unit(cls, v: str) -> str:
        if v not in UNITS:
            raise ValueError("unknown unit")
        return v

    @field_validator("vat_class")
    @classmethod
    def _vat(cls, v: str) -> str:
        if v not in VAT_CLASSES:
            raise ValueError("unknown VAT class")
        return v


def _product(p: Product) -> dict:
    return {
        "id": str(p.id), "sku": p.sku, "barcode": p.barcode, "name": p.name,
        "category_id": str(p.category_id) if p.category_id else None,
        "category": p.category.name if p.category else None, "unit": p.unit, "price": p.price,
        "price_includes_vat": p.price_includes_vat, "prices": p.prices(),
        "vat_class": p.vat_class, "needs_prescription": p.needs_prescription,
        "tracks_lots": p.tracks_lots, "is_active": p.is_active,
        "reorder_level": format(p.reorder_level.normalize(), "f") if p.reorder_level is not None else None,
        "plu": p.plu, "kitchen": p.kitchen,
        "shelves": sorted(({"branch_id": str(s.branch_id), "branch": s.branch.name, "shelf": s.shelf}
                           for s in p.shelves), key=lambda s: s["branch"]),
        "packs": [{"id": str(k.id), "name": k.name, "size": format(k.size.normalize(), "f"), "barcode": k.barcode,
                   "price": k.price, "gross": unit_gross(p, None, k), "is_active": k.is_active} for k in p.packs],
    }


def _get_product(db: Session, person: Person, product_id: uuid.UUID) -> Product:
    product = db.scalar(select(Product).where(Product.id == product_id, Product.org_id == person.org_id))
    if product is None:
        raise problem(404, "not_found")
    return product


def _check_product(db: Session, person: Person, data: ProductIn, exclude: uuid.UUID | None = None) -> None:
    def taken(column, value) -> bool:
        query = select(Product.id).where(Product.org_id == person.org_id, column == value)
        if exclude is not None:
            query = query.where(Product.id != exclude)
        return db.scalar(query) is not None

    if taken(Product.sku, data.sku):
        raise problem(409, "sku_taken", "sku")
    barcode = _clean(data.barcode)
    if barcode and (taken(Product.barcode, barcode) or db.scalar(
            select(ProductPack.id).where(ProductPack.org_id == person.org_id, ProductPack.barcode == barcode))):
        raise problem(409, "barcode_taken", "barcode")
    if data.plu and taken(Product.plu, data.plu.zfill(5)):
        raise problem(409, "plu_taken", "plu")
    if data.category_id is not None:
        _get_category(db, person, data.category_id)  # 404 if it is not this business's


def _save(db: Session, product: Product) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "sku_taken", "sku")


@router.get("/products")
def list_products(
    q: str = "", category_id: uuid.UUID | None = None, active: bool | None = None,
    limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0), person: Person = Depends(current_person),
    db: Session = Depends(tenant_db),
):
    """Products by name; offset pages through them all (the till keeps a copy to sell without internet)."""
    query = select(Product).where(Product.org_id == person.org_id)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(Product.name).like(like), func.lower(Product.sku).like(like),
                                Product.barcode == q.strip()))
    if category_id is not None:
        query = query.where(Product.category_id == category_id)
    if active is not None:
        query = query.where(Product.is_active.is_(active))
    rows = db.scalars(query.order_by(Product.name, Product.id).offset(offset).limit(limit)).all()
    return [_product(p) for p in rows]


@router.post("/products", status_code=201)
def create_product(data: ProductIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    _check_product(db, person, data)
    product = Product(org_id=person.org_id, **{**data.model_dump(), "barcode": _clean(data.barcode), "plu": data.plu.zfill(5) if data.plu else None})
    db.add(product)
    _save(db, product)
    db.refresh(product)
    return _product(product)


@router.get("/products/{product_id}")
def get_product(product_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return _product(_get_product(db, person, product_id))


@router.patch("/products/{product_id}")
def update_product(product_id: uuid.UUID, data: ProductIn, person: Person = Depends(manager),
                   db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    _check_product(db, person, data, exclude=product.id)
    for key, value in {**data.model_dump(), "barcode": _clean(data.barcode), "plu": data.plu.zfill(5) if data.plu else None}.items():
        setattr(product, key, value)
    _save(db, product)
    db.refresh(product)
    return _product(product)


class ShelvesIn(BaseModel):
    # branch id -> shelf, e.g. {"<branch id>": "Aisle 3 · Shelf B"}; an empty text removes it.
    shelves: dict[uuid.UUID, str] = Field(max_length=200)


@router.put("/products/{product_id}/shelves")
def set_shelves(product_id: uuid.UUID, data: ShelvesIn, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    current = {s.branch_id: s for s in db.scalars(select(ProductShelf).where(ProductShelf.product_id == product.id))}
    for branch_id, shelf in data.shelves.items():
        _get_branch(db, person, branch_id)
        shelf = shelf.strip()[:60]
        row = current.get(branch_id)
        if not shelf:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(ProductShelf(org_id=person.org_id, branch_id=branch_id, product_id=product.id, shelf=shelf))
        else:
            row.shelf = shelf
    db.commit()
    db.expire_all()
    return _product(_get_product(db, person, product_id))



# ---------- import from Excel (CSV) ----------

IMPORT_COLUMNS = ["sku", "name", "price", "barcode", "category", "unit", "vat_class", "price_includes_vat",
                  "needs_prescription", "tracks_lots", "reorder_level", "is_active"]
YES = {"yes", "y", "true", "1", "oui", "yego", "ndiyo"}
NO = {"no", "n", "false", "0", "non", "oya", "hapana", ""}


@router.get("/products/import/template")
def import_template(person: Person = Depends(current_person)):
    rows = [IMPORT_COLUMNS,
            ["SODA-50", "Soda 50 cl", "1000", "6001234567890", "Drinks", "bottle", "B", "yes", "no", "no", "24", "yes"],
            ["AMOX-500", "Amoxicillin 500 mg", "3000", "", "Antibiotics", "box", "A", "yes", "yes", "yes", "10", "yes"]]
    out = io.StringIO()
    out.write("\ufeff")
    csv.writer(out).writerows(rows)
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="nezal-products-template.csv"'})


def _flag(value: str, default: bool) -> bool | None:
    value = (value or "").strip().lower()
    if value == "":
        return default
    if value in YES:
        return True
    if value in NO:
        return False
    return None


@router.post("/products/import")
async def import_products(request: Request, dry_run: bool = True, person: Person = Depends(manager),
                          db: Session = Depends(tenant_db)):
    """CSV with a header row (see the template). Products are matched by SKU: new ones are created,
    existing ones updated; categories are created by name. With dry_run, nothing is saved."""
    raw = await request.body()
    if len(raw) > 5_000_000:
        raise problem(413, "file_too_big")
    text_ = raw.decode("utf-8-sig", errors="replace")
    sample = text_[:2000]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","  # Excel in French saves with ;
    reader = csv.DictReader(io.StringIO(text_), delimiter=delimiter)
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    if not {"sku", "name", "price"} <= set(headers):
        raise problem(422, "import_columns")
    reader.fieldnames = headers
    errors, rows = [], []
    categories = {c.name.lower(): c for c in db.scalars(select(Category).where(Category.org_id == person.org_id))}
    seen = set()
    for n, raw_row in enumerate(reader, start=2):  # row 1 is the header
        if n > 5001:
            raise problem(413, "too_many_rows")
        row = {k: (v or "").strip() for k, v in raw_row.items() if k}
        if not any(row.values()):
            continue
        flags = {k: _flag(row.get(k, ""), d) for k, d in
                 (("price_includes_vat", True), ("needs_prescription", False), ("tracks_lots", False), ("is_active", True))}
        bad = [k for k, v in flags.items() if v is None]
        if bad:
            errors.append({"row": n, "field": bad[0], "code": "yes_or_no"})
            continue
        price = row.get("price", "").replace(" ", "").replace(",", "")
        try:
            data = ProductIn(
                sku=row.get("sku", ""), name=row.get("name", ""), barcode=row.get("barcode") or None,
                unit=(row.get("unit") or "piece").lower(), price=int(Decimal(price or "0")),
                vat_class=(row.get("vat_class") or "B").upper(), reorder_level=row.get("reorder_level") or None,
                **flags,
            )
        except (ValidationError, ArithmeticError, ValueError) as err:
            field = err.errors()[0]["loc"][0] if isinstance(err, ValidationError) else "price"
            errors.append({"row": n, "field": str(field), "code": "invalid"})
            continue
        if data.sku.lower() in seen:
            errors.append({"row": n, "field": "sku", "code": "duplicate_in_file"})
            continue
        seen.add(data.sku.lower())
        rows.append((n, data, row.get("category", "")))

    created = updated = 0
    if not errors:
        for n, data, category_name in rows:
            existing = db.scalar(select(Product).where(Product.org_id == person.org_id, Product.sku == data.sku))
            barcode = _clean(data.barcode)
            if barcode and db.scalar(select(Product.id).where(
                    Product.org_id == person.org_id, Product.barcode == barcode,
                    Product.sku != data.sku)):
                errors.append({"row": n, "field": "barcode", "code": "barcode_taken"})
                continue
            category = None
            if category_name:
                category = categories.get(category_name.lower())
                if category is None:
                    category = Category(org_id=person.org_id, name=category_name[:80])
                    db.add(category)
                    db.flush()
                    categories[category_name.lower()] = category
            values = {**data.model_dump(exclude={"category_id"}), "barcode": barcode,
                      "category_id": category.id if category else (existing.category_id if existing else None)}
            if existing is None:
                db.add(Product(org_id=person.org_id, **values))
                created += 1
            else:
                for key, value in values.items():
                    setattr(existing, key, value)
                updated += 1
            db.flush()
    if errors or dry_run:
        db.rollback()
        would = {"create": sum(1 for _, d, _ in rows if not db.scalar(select(Product.id).where(
            Product.org_id == person.org_id, Product.sku == d.sku)))}
        return {"saved": False, "rows": len(rows), "would_create": would["create"],
                "would_update": len(rows) - would["create"], "errors": errors[:200]}
    db.commit()
    return {"saved": True, "rows": len(rows), "created": created, "updated": updated, "errors": []}
