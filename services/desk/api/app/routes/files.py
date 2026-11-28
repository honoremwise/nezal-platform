"""Uploading and opening the files of a request.

The browser sends the file as it is (the body of the request), with its name in the X-File-Name header, and
gets back an id and a claim; it then sends both with the request or the answer the file belongs to.
Opening a file: whoever may read the ticket (its requester, its desk's agents, its approvers), or the requester
through the ticket's secret link.
"""

import uuid
from datetime import timedelta
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import files
from ..auth import Person, current_person
from ..models import Attachment, utcnow
from .api import problem, tenant_db
from .public import _by_token, public_db
from .tickets import _ticket

router = APIRouter(prefix="/api")
PUBLIC_PER_HOUR = 60  # uploads from the help centre and ticket links, per business


async def _store(request: Request, db: Session, org_id, uploader: str) -> dict:
    size = int(request.headers.get("content-length") or 0)
    if size > files.MAX_BYTES:
        raise problem(413, "file_too_big")
    data = await request.body()
    name, content_type = files.check(unquote(request.headers.get("x-file-name") or ""), data)
    import secrets
    a = Attachment(org_id=org_id, claim=secrets.token_urlsafe(24), filename=name, content_type=content_type,
                   size=len(data), data=data, uploaded_by=uploader)
    db.add(a)
    db.commit()
    return {**files.meta(a), "claim": a.claim}


def _send(a: Attachment) -> Response:
    inline = a.content_type.split(";")[0] in files.OPENS_IN_BROWSER
    disposition = f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(a.filename)}"
    return Response(a.data, media_type=a.content_type, headers={
        "Content-Disposition": disposition, "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"})


@router.post("/files", status_code=201)
async def upload(request: Request, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return await _store(request, db, person.org_id, person.email.lower())


@router.get("/files/{file_id}")
def open_file(file_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = db.get(Attachment, file_id)
    if a is None or a.ticket_id is None:
        raise problem(404, "not_found")
    t, agent = _ticket(db, person, a.ticket_id)  # 404 for anyone who may not read the ticket
    if not agent and a.message_id is not None:
        from ..models import Message
        m = db.get(Message, a.message_id)
        if m is not None and m.kind == "note":
            raise problem(404, "not_found")  # a file on an internal note stays with the desk
    return _send(a)


@router.post("/public/files", status_code=201)
async def public_upload(request: Request, db: Session = Depends(public_db)):
    from ..models import Business

    b = db.scalar(select(Business))
    recent = db.scalar(select(func.count()).select_from(Attachment).where(
        Attachment.uploaded_by == "public", Attachment.created_at > utcnow() - timedelta(hours=1)))
    if recent >= PUBLIC_PER_HOUR:
        raise problem(429, "too_many_requests")
    return await _store(request, db, b.id, "public")


@router.get("/public/t/{token}/files/{file_id}")
def open_public_file(token: str, file_id: uuid.UUID, db: Session = Depends(public_db)):
    t = _by_token(db, token)
    a = db.get(Attachment, file_id)
    if a is None or a.ticket_id != t.id:
        raise problem(404, "not_found")
    if a.message_id is not None:
        from ..models import Message
        m = db.get(Message, a.message_id)
        if m is not None and m.kind == "note":
            raise problem(404, "not_found")
    return _send(a)
