"""Documents applicants send: PDF, JPEG or PNG, up to 5 MB each. The type comes from the file name and must match
the file's first bytes, so a program renamed to "certificate.pdf" is refused. They open in the browser for the
admissions office, in a sandbox."""

import re

from fastapi import Response

from .routes.api import problem

MAX_BYTES = 5 * 1024 * 1024
TYPES = {
    "pdf": ("application/pdf", b"%PDF-"),
    "jpg": ("image/jpeg", b"\xff\xd8\xff"),
    "jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}


def clean_name(name: str) -> str:
    name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]+", "_", name).strip(" .") or "file"
    return name[-200:]


def check(name: str, data: bytes) -> tuple[str, str]:
    """(clean file name, content type), or a problem: empty, too big, not a PDF/JPEG/PNG, or not what it says."""
    if not data:
        raise problem(422, "file_empty")
    if len(data) > MAX_BYTES:
        raise problem(413, "file_too_big")
    name = clean_name(name)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in TYPES or not data.startswith(TYPES[ext][1]):
        raise problem(415, "file_type")
    return name, TYPES[ext][0]


def send(filename: str, content_type: str, data: bytes) -> Response:
    from urllib.parse import quote

    return Response(data, media_type=content_type, headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(filename)}", "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=3600",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"})
