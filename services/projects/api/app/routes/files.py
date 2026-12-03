"""Uploading and opening the files of a task.

The browser sends the file as it is (the body of the request), with its name in the X-File-Name header, and
gets back an id and a claim; it then sends both with the task or the comment the file belongs to. A file opens for
whoever may see its task.
"""

import secrets
import uuid
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import files
from ..auth import Person, current_person
from ..models import Attachment
from ..service import get_task, problem
from .api import tenant_db

router = APIRouter(prefix="/api")


@router.post("/files", status_code=201)
async def upload(request: Request, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    size = int(request.headers.get("content-length") or 0)
    if size > files.MAX_BYTES:
        raise problem(413, "file_too_big")
    data = await request.body()
    name, content_type = files.check(unquote(request.headers.get("x-file-name") or ""), data)
    a = Attachment(org_id=person.org_id, claim=secrets.token_urlsafe(24), filename=name, content_type=content_type,
                   size=len(data), data=data, uploaded_by=person.email.lower())
    db.add(a)
    db.commit()
    return {**files.meta(a), "claim": a.claim}


@router.get("/files/{file_id}")
def open_file(file_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = db.get(Attachment, file_id)
    if a is None or a.task_id is None:
        raise problem(404, "not_found")
    get_task(db, person, a.task_id)  # 404 for anyone who cannot see the task
    inline = a.content_type.split(";")[0] in files.OPENS_IN_BROWSER
    disposition = f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(a.filename)}"
    return Response(a.data, media_type=a.content_type, headers={
        "Content-Disposition": disposition, "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"})
