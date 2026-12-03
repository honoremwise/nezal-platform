"""Bank and mobile money feeds: statement lines arriving by themselves on a bank or MoMo account, matched with the
books like an imported statement.

Each feed has a secret address (https://finance.<company>.<domain>/api/feeds/<key>), shown once. What can be sent to it:
- lines: {"lines": [{"date": "2026-12-01", "amount": 25000, "description": "...", "reference": "..."}]} (+ in, - out),
  from a bank's or aggregator's push, or another program;
- an MTN MoMo callback, as MTN sends it ("financialTransactionId", "amount", "status", and "payer" for money in or
  "payee" for money out); only SUCCESSFUL ones count;
- a statement email, as the mail provider passes it on (Postmark-style JSON: "Attachments": [{"Name", "Content"
  base64}]; or "attachments": [{"filename", "content"}]): each CSV or Excel attachment is read like an imported statement.
The bank or MTN agreement, and the mail provider's inbound address, are set up outside Nezal; this is where they deliver.
"""

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, business_slug, current_person
from ..db import tenant_session
from ..models import BankFeed, Business, utcnow
from ..service import audit, problem
from .api import bookkeeper, tenant_db, who
from .banking import _bank, _rows, add_line, add_rows, auto_match

router = APIRouter(prefix="/api")
MAX_BYTES = 5 * 1024 * 1024


def feed_out(f: BankFeed) -> dict:
    return {"id": str(f.id), "name": f.name, "kind": f.kind, "prefix": f.prefix, "received": f.received,
            "last_received_at": f.last_received_at.isoformat() if f.last_received_at else None, "revoked": f.revoked_at is not None,
            "created_at": f.created_at.isoformat() if f.created_at else None}


@router.get("/banking/{account_id}/feeds")
def feeds(account_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = _bank(db, person, account_id)
    return [feed_out(f) for f in db.scalars(select(BankFeed).where(BankFeed.account_id == a.id).order_by(BankFeed.created_at.desc()))]


class FeedIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: str = Field(default="push", pattern="^(push|email)$")


@router.post("/banking/{account_id}/feeds", status_code=201)
def add_feed(account_id: uuid.UUID, data: FeedIn, request: Request, person: Person = Depends(bookkeeper),
             db: Session = Depends(tenant_db)):
    """A new feed: its secret address is shown this once."""
    if person.role not in ("owner", "admin"):
        raise problem(403, "owners_only")
    a = _bank(db, person, account_id)
    secret = secrets.token_urlsafe(32)
    f = BankFeed(org_id=person.org_id, account_id=a.id, name=data.name.strip(), kind=data.kind, prefix=secret[:12],
                 secret_hash=hashlib.sha256(secret.encode()).hexdigest(), received=0, created_by=who(person))
    db.add(f)
    audit(db, person.org_id, person.email, who(person), "feed.added", f"{a.name} · {f.name}", kind=f.kind)
    db.commit()
    key = f"{person.org_id.hex}.{secret}"
    host = request.headers.get("host") or ""
    return {**feed_out(f), "key": key, "url": f"{request.url.scheme}://{host}/api/feeds/{key}"}


@router.delete("/banking/{account_id}/feeds/{feed_id}")
def revoke_feed(account_id: uuid.UUID, feed_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    a = _bank(db, person, account_id)
    f = db.get(BankFeed, feed_id)
    if f is None or f.account_id != a.id:
        raise problem(404, "not_found")
    f.revoked_at = f.revoked_at or utcnow()
    audit(db, person.org_id, person.email, who(person), "feed.revoked", f"{a.name} · {f.name}")
    db.commit()
    return feed_out(f)


def _when(value) -> date:
    """2026-12-01, 2026-12-01T10:00:00Z or 01/12/2026; else today."""
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        pass
    try:
        return datetime.strptime(text[:10], "%d/%m/%Y").date()
    except ValueError:
        return date.today()


def _amount(value) -> int | None:
    try:
        return round(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None


@router.post("/feeds/{key}")
async def receive(key: str, request: Request):
    """Lines, an MTN MoMo callback, or a statement email, for the feed whose secret address this is."""
    try:
        org_hex, secret = key.split(".", 1)
        org_id = uuid.UUID(org_hex)
    except ValueError:
        raise HTTPException(status_code=404) from None
    body = await request.body()
    if len(body) > MAX_BYTES:
        raise problem(413, "file_too_big")
    try:
        import json

        data = json.loads(body or b"{}")
    except ValueError:
        raise problem(422, "not_json") from None
    with tenant_session(org_id) as db:
        b = db.get(Business, org_id)
        f = db.scalar(select(BankFeed).where(BankFeed.org_id == org_id, BankFeed.prefix == secret[:12], BankFeed.revoked_at.is_(None)))
        if b is None or f is None or b.slug != business_slug(request) or \
                not hmac.compare_digest(f.secret_hash, hashlib.sha256(secret.encode()).hexdigest()):
            raise HTTPException(status_code=404)
        from ..models import Account

        a = db.get(Account, f.account_id)
        added = skipped = 0
        lower = {str(k).lower(): v for k, v in data.items()} if isinstance(data, dict) else {}
        if isinstance(lower.get("lines"), list):
            for x in lower["lines"][:1000]:
                amount = _amount((x or {}).get("amount"))
                if not amount:
                    skipped += 1
                    continue
                new = add_line(db, a, _when(x.get("date")), amount, str(x.get("description") or "")[:300], str(x.get("reference") or "") or None)
                added, skipped = added + new, skipped + (not new)
        elif "financialtransactionid" in lower or "externalid" in lower:  # an MTN MoMo callback
            amount = _amount(lower.get("amount"))
            if str(lower.get("status") or "").upper() == "SUCCESSFUL" and amount:
                party = lower.get("payer") or lower.get("payee") or {}
                outgoing = "payee" in lower and "payer" not in lower
                who_ = (party or {}).get("partyId") or ""
                text = f"MoMo {'to' if outgoing else 'from'} {who_}: {lower.get('payermessage') or lower.get('payeenote') or ''}".strip(": ")
                new = add_line(db, a, date.today(), -amount if outgoing else amount, text,
                               str(lower.get("financialtransactionid") or lower.get("externalid")))
                added, skipped = added + new, skipped + (not new)
            else:
                skipped += 1
        elif isinstance(lower.get("attachments"), list):  # a statement email
            for att in lower["attachments"][:10]:
                att = {str(k).lower(): v for k, v in (att or {}).items()}
                name = str(att.get("name") or att.get("filename") or "statement.csv")
                if not name.lower().endswith((".csv", ".xlsx", ".xls", ".txt")):
                    continue
                try:
                    content = base64.b64decode(str(att.get("content") or ""))
                    n, s, _bad = add_rows(db, a, _rows(name, content))
                except HTTPException:
                    continue
                added, skipped = added + n, skipped + s
        else:
            raise problem(422, "unknown_shape")
        matched = auto_match(db, a)
        f.received += added
        f.last_received_at = utcnow()
        db.commit()
        return {"added": added, "skipped": skipped, "matched": matched}
