"""Files people add to requests: what is accepted, and joining an upload to its ticket or message.

Accepted: pictures (PNG, JPEG, GIF, WebP), PDF, Word, Excel, PowerPoint, OpenDocument, plain text and CSV, up to
10 MB each. The type comes from the file name and must match the file's first bytes, so a program renamed to
"quote.pdf" is refused. Pictures and PDFs open in the browser; everything else downloads. SVG and HTML are never
accepted (a browser would run what is inside them).
"""

import re
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Attachment, utcnow
from .service import problem

MAX_BYTES = 10 * 1024 * 1024
MAX_PER_SEND = 10
CLAIM_HOURS = 24

ZIP, OLE = (b"PK\x03\x04",), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)
TYPES = {
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "gif": ("image/gif", (b"GIF87a", b"GIF89a")),
    "webp": ("image/webp", (b"RIFF",)),
    "pdf": ("application/pdf", (b"%PDF-",)),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ZIP),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ZIP),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ZIP),
    "odt": ("application/vnd.oasis.opendocument.text", ZIP),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", ZIP),
    "doc": ("application/msword", OLE),
    "xls": ("application/vnd.ms-excel", OLE),
    "txt": ("text/plain; charset=utf-8", None),
    "csv": ("text/csv; charset=utf-8", None),
}
OPENS_IN_BROWSER = {"image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf"}


def clean_name(name: str) -> str:
    name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]+", "_", name).strip(" .") or "file"
    return name[-200:]


def check(name: str, data: bytes) -> tuple[str, str]:
    """(clean file name, content type) or a problem: too big, empty, a type not accepted, or not what it says."""
    if not data:
        raise problem(422, "file_empty")
    if len(data) > MAX_BYTES:
        raise problem(413, "file_too_big")
    name = clean_name(name)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in TYPES:
        raise problem(415, "file_type")
    content_type, starts = TYPES[ext]
    if starts is None:
        if b"\x00" in data[:8192]:
            raise problem(415, "file_type")
        try:
            data[:8192].decode("utf-8")
        except UnicodeDecodeError:
            try:
                data[:8191].decode("utf-8")  # cut in the middle of a letter
            except UnicodeDecodeError:
                raise problem(415, "file_type") from None
    elif not any(data.startswith(s) for s in starts) or (ext == "webp" and data[8:12] != b"WEBP"):
        raise problem(415, "file_type")
    return name, content_type


def meta(a: Attachment) -> dict:
    return {"id": str(a.id), "name": a.filename, "size": a.size, "type": a.content_type.split(";")[0]}


def claimable(db: Session, refs: list[dict], uploader: str) -> dict[str, Attachment]:
    """The uploads these references point to, if this uploader made them and they are not used yet."""
    if len(refs) > MAX_PER_SEND * 3:
        raise problem(422, "too_many_files", "attachments")
    found: dict[str, Attachment] = {}
    for i, ref in enumerate(refs):
        try:
            file_id = uuid.UUID(str(ref.get("id")))
        except (ValueError, AttributeError):
            raise problem(422, "invalid", f"attachments.{i}") from None
        a = db.get(Attachment, file_id)
        if (a is None or a.claim != str(ref.get("claim") or "") or a.ticket_id is not None or a.uploaded_by != uploader
                or a.created_at < utcnow() - timedelta(hours=CLAIM_HOURS)):
            raise problem(422, "file_unknown", f"attachments.{i}")
        found[str(a.id)] = a
    return found


def refs_in(raw: dict, fields: list[dict]) -> list[dict]:
    """The file references given as answers to the form's file fields."""
    out = []
    for f in fields:
        if f["kind"] == "file":
            value = raw.get(f["key"]) or []
            out += [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, dict)]
    return out


def join(files: dict[str, Attachment], ticket_id: uuid.UUID, message_id: uuid.UUID | None, keys: dict[str, str] | None = None) -> None:
    for a in files.values():
        a.ticket_id, a.message_id = ticket_id, message_id
        a.field_key = (keys or {}).get(str(a.id))


def of_ticket(db: Session, ticket_id: uuid.UUID) -> list[dict]:
    """The ticket's files, without their content: id, name, size, type, the message and the form field they go with."""
    rows = db.execute(select(Attachment.id, Attachment.filename, Attachment.size, Attachment.content_type,
                             Attachment.message_id, Attachment.field_key)
                      .where(Attachment.ticket_id == ticket_id).order_by(Attachment.created_at)).all()
    return [{"id": str(r.id), "name": r.filename, "size": r.size, "type": r.content_type.split(";")[0],
             "message_id": str(r.message_id) if r.message_id else None, "field_key": r.field_key} for r in rows]


def remove_unused(db: Session) -> int:
    """Uploads never sent with a request or an answer, after a day."""
    old = db.scalars(select(Attachment).where(Attachment.ticket_id.is_(None),
                                              Attachment.created_at < utcnow() - timedelta(hours=CLAIM_HOURS))).all()
    for a in old:
        db.delete(a)
    return len(old)
