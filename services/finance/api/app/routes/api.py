"""/api: health, who is signed in, the company's bookkeeping settings, the audit history and search."""

import uuid
from collections.abc import Iterator
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..config import get_settings
from ..db import session_for
from ..models import AuditEntry, Bill, Business, Contact, Invoice
from ..service import EMAIL, audit, clean, problem

router = APIRouter(prefix="/api")

# Applications with a web address of their own; the others are not open yet.
WEB_APPLICATIONS = ("pos", "hr", "servicedesk", "campus", "tasks", "projects", "finance")


def tenant_db(person: Person = Depends(current_person)) -> Iterator[Session]:
    yield from session_for(person.org_id)


def bookkeeper(person: Person = Depends(current_person)) -> Person:
    """Changes to the books: business owners and administrators, and people made manager of Finance.
    Everyone else who may open Finance sees the books and the reports."""
    if not person.can_manage:
        raise HTTPException(status_code=403, detail={"code": "bookkeepers_only"})
    return person


def who(person: Person) -> str:
    return person.name or person.email


def applications(person: Person) -> list[dict]:
    settings = get_settings()
    codes = [c for c in person.my_apps if c in WEB_APPLICATIONS] or [settings.application_code]
    return [{"code": c, "url": f"{settings.public_scheme}://{c}.{person.org_slug}.{settings.base_domain}/",
             "current": c == settings.application_code} for c in codes]


@router.get("/health")
def health():
    from sqlalchemy import text

    from ..db import SessionLocal
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={"code": "database_unreachable"}) from None
    return {"ok": True}


def company_out(b: Business) -> dict:
    return {"name": b.name, "currency": b.currency, "fiscal_start_month": b.fiscal_start_month, "vat_registered": b.vat_registered,
            "tin": b.tin, "address": b.address, "phone": b.phone, "email": b.email, "invoice_note": b.invoice_note,
            "closed_until": b.closed_until.isoformat() if b.closed_until else None, "emails_enabled": b.emails_enabled}


@router.get("/me")
def me(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    return {
        "applications": applications(person),
        "user": {"id": str(person.user_id), "name": person.name, "email": person.email, "locale": person.locale},
        "business": {"id": str(person.org_id), "name": person.org_name, "slug": person.org_slug},
        "role": person.role, "is_admin": person.can_manage, "expires": person.expires,
        "company": company_out(b) if b else None,
    }


class CompanyIn(BaseModel):
    fiscal_start_month: int = Field(default=1, ge=1, le=12)
    vat_registered: bool = True
    tin: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)
    invoice_note: str | None = Field(default=None, max_length=500)
    closed_until: date | None = None  # books closed up to this date: nothing on or before it changes
    emails_enabled: bool = True


@router.put("/company")
def save_company(data: CompanyIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    email = (clean(data.email) or "").lower() or None
    if email and not EMAIL.match(email):
        raise problem(422, "invalid", "email")
    before = b.closed_until
    # The company details are shared by every Nezal application: changed here by an owner or administrator only,
    # and sent to the Nezal account, which passes them on to the others.
    shared = {"tin": clean(data.tin), "address": clean(data.address), "phone": clean(data.phone), "email": email,
              "payment_details": clean(data.invoice_note)}
    now = {"tin": b.tin, "address": b.address, "phone": b.phone, "email": b.email, "payment_details": b.invoice_note}
    changed = {k: v for k, v in shared.items() if v != now[k]}
    if changed:
        if person.role not in ("owner", "admin"):
            raise problem(403, "company_owners_only")
        from ..events import record

        record(db, "finance.company.changed", b.id, by=person.email, **changed)
    b.fiscal_start_month, b.vat_registered = data.fiscal_start_month, data.vat_registered
    b.tin, b.address, b.phone, b.email = clean(data.tin), clean(data.address), clean(data.phone), email
    b.invoice_note, b.closed_until, b.emails_enabled = clean(data.invoice_note), data.closed_until, data.emails_enabled
    audit(db, person.org_id, person.email, who(person), "company.saved", b.name,
          **({"closed_until": data.closed_until.isoformat() if data.closed_until else None} if before != data.closed_until else {}))
    db.commit()
    return company_out(b)


@router.get("/audit")
def history(limit: int = Query(100, ge=1, le=500), person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(AuditEntry).where(AuditEntry.org_id == person.org_id).order_by(AuditEntry.at.desc()).limit(limit))
    return [{"at": e.at.isoformat(), "who": e.who_name, "email": e.who_email, "action": e.action, "target": e.target,
             "detail": e.detail} for e in rows]


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=80), person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Customers and vendors by name, invoices and bills by number or reference."""
    text = q.strip()
    like = f"%{text}%"
    contacts = db.scalars(select(Contact).where(Contact.org_id == person.org_id, Contact.name.ilike(like)).order_by(Contact.name).limit(8))
    found = [{"kind": "contact", "id": str(c.id), "title": c.name, "sub": c.kind} for c in contacts]
    number = int(text) if text.isdigit() else None
    for model, kind in ((Invoice, "invoice"), (Bill, "bill")):
        q2 = select(model).where(model.org_id == person.org_id)
        q2 = q2.where((model.number == number) | model.reference.ilike(like)) if number is not None else q2.where(model.reference.ilike(like))
        for d in db.scalars(q2.order_by(model.date.desc()).limit(6)):
            found.append({"kind": kind, "id": str(d.id), "title": f"{kind.title()} {d.number}", "sub": f"{d.contact.name} · {d.total:,}"})
    return found


# ---------- API keys ----------
# Other programs (a website, a payment provider, an accounting tool) use the API with a key of this business:
# Authorization: Bearer <key>. A read key reads; a write key also changes the books. The API is described at /api/docs.

class ApiKeyIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    scope: str = Field(default="read", pattern="^(read|write)$")


def _key_out(k) -> dict:
    return {"id": str(k.id), "name": k.name, "prefix": k.prefix, "scope": k.scope, "created_by": k.created_by,
            "created_at": k.created_at.isoformat() if k.created_at else None,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None, "revoked": k.revoked_at is not None}


def _key_owner(person: Person) -> None:
    if person.role not in ("owner", "admin") or person.name.startswith("API · "):
        raise problem(403, "owners_only")


@router.get("/api-keys")
def api_keys(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from ..models import ApiKey

    _key_owner(person)
    return [_key_out(k) for k in db.scalars(select(ApiKey).where(ApiKey.org_id == person.org_id).order_by(ApiKey.created_at.desc()))]


@router.post("/api-keys", status_code=201)
def add_api_key(data: ApiKeyIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A new key, shown once (only its hash is kept)."""
    import hashlib
    import secrets

    from ..models import ApiKey

    _key_owner(person)
    secret = secrets.token_urlsafe(32)
    k = ApiKey(org_id=person.org_id, name=data.name.strip(), prefix=secret[:12], secret_hash=hashlib.sha256(secret.encode()).hexdigest(),
               scope=data.scope, created_by=who(person))
    db.add(k)
    audit(db, person.org_id, person.email, who(person), "api_key.added", k.name, scope=k.scope)
    db.commit()
    return {**_key_out(k), "key": f"nzf_{person.org_id.hex}_{secret}"}


@router.delete("/api-keys/{key_id}")
def revoke_api_key(key_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from ..models import ApiKey, utcnow

    _key_owner(person)
    k = db.get(ApiKey, key_id)
    if k is None or k.org_id != person.org_id:
        raise problem(404, "not_found")
    k.revoked_at = k.revoked_at or utcnow()
    audit(db, person.org_id, person.email, who(person), "api_key.revoked", k.name)
    db.commit()
    return _key_out(k)
