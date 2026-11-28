"""Profile pictures. Everyone can put up their own; HR can put one up for anybody. Everyone in the company sees
them (directory, org chart, menus). Whatever is uploaded is turned into a small square JPEG: the original file,
with its location and camera details, is never kept.
"""

import io
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from ..auth import Person, current_person, manager
from ..models import Employee, utcnow
from .api import my_employee, problem, tenant_db

router = APIRouter(prefix="/api")

MAX_UPLOAD = 8_000_000  # bytes, before shrinking
SIZE = 320  # pixels, square


def photo_url(e: Employee) -> str | None:
    """Where the screens load the picture; the time in it makes browsers fetch a new one after a change."""
    return f"/api/employees/{e.id}/photo?v={int(e.photo_at.timestamp())}" if e.photo_at else None


def shrink(raw: bytes) -> bytes:
    """A centred square JPEG of SIZE pixels from a JPEG, PNG or WebP picture; 422 for anything else."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.format not in ("JPEG", "PNG", "WEBP"):
                raise problem(422, "photo_type")
            img = ImageOps.exif_transpose(img)  # phone pictures the right way up
            img = ImageOps.fit(img.convert("RGB"), (SIZE, SIZE), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, "JPEG", quality=85, optimize=True)  # no EXIF: location and camera details are dropped
            return out.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        raise problem(422, "photo_type") from None


async def _set(request: Request, db: Session, e: Employee) -> dict:
    raw = await request.body()
    if not raw:
        raise problem(422, "file_empty")
    if len(raw) > MAX_UPLOAD:
        raise problem(413, "file_too_big")
    e.photo, e.photo_at = shrink(raw), utcnow()
    db.commit()
    return {"photo": photo_url(e)}


def _clear(db: Session, e: Employee) -> Response:
    e.photo, e.photo_at = None, None
    db.commit()
    return Response(status_code=204)


def _mine(db: Session, person: Person) -> Employee:
    e = my_employee(db, person)
    if e is None:
        raise problem(404, "not_found")
    return e


def _theirs(db: Session, person: Person, employee_id: uuid.UUID) -> Employee:
    if not person.can("people"):
        raise problem(403, "no_people_access")
    e = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.org_id == person.org_id))
    if e is None or e.anonymised_at is not None:
        raise problem(404, "not_found")
    return e


@router.put("/me/photo")
async def set_my_photo(request: Request, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The picture is the request body (JPEG, PNG or WebP)."""
    return await _set(request, db, _mine(db, person))


@router.get("/me/photo")
def get_my_photo(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The signed-in person's own picture (the other Nezal applications show it in their header)."""
    e = my_employee(db, person)
    if e is not None:
        e = db.scalar(select(Employee).options(undefer(Employee.photo)).where(Employee.id == e.id))
    if e is None or not e.photo or e.anonymised_at is not None:
        raise problem(404, "not_found")
    return Response(e.photo, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.delete("/me/photo", status_code=204)
def remove_my_photo(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return _clear(db, _mine(db, person))


@router.put("/employees/{employee_id}/photo")
async def set_photo(employee_id: uuid.UUID, request: Request, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return await _set(request, db, _theirs(db, person, employee_id))


@router.delete("/employees/{employee_id}/photo", status_code=204)
def remove_photo(employee_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return _clear(db, _theirs(db, person, employee_id))


@router.get("/employees/{employee_id}/photo")
def get_photo(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = db.scalar(select(Employee).options(undefer(Employee.photo)).where(Employee.id == employee_id, Employee.org_id == person.org_id))
    if e is None or not e.photo:
        raise problem(404, "not_found")
    return Response(e.photo, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})
