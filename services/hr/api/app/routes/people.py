"""Directory, org chart, employee documents, and onboarding/offboarding checklists and tasks.

- Everyone in the business sees the directory and org chart (name, job, department, work
  contact, who they report to): no salaries, identity numbers or bank details.
- Documents: owners, administrators and HR managers see all; an employee sees the ones shared
  with them. Files are checked by content (PDF, images, Word/Excel) and always downloaded.
- Tasks come from checklists or are added by hand. Tasks for the employee can be ticked by them.
"""

import re
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import viewed
from .. import checklists
from ..auth import Person, current_person, manager
from ..models import Checklist, ChecklistItem, Document, Employee, Task, utcnow
from .api import clean, my_employee, problem, tenant_db, today, who
from .photos import photo_url
from .employees import get_employee

router = APIRouter(prefix="/api")
MAX_FILE = 5_000_000


# ---------- directory and org chart ----------

def _card(e: Employee) -> dict:
    return {"id": str(e.id), "name": e.full_name, "job_title": e.job_title,
            "department": e.department.name if e.department else None, "phone": e.phone, "email": e.email,
            "manager_id": str(e.manager_id) if e.manager_id else None,
            "manager": e.manager.full_name if e.manager else None, "hire_date": e.hire_date.isoformat(),
            "birthday": e.date_of_birth.strftime("%m-%d") if e.date_of_birth else None, "photo": photo_url(e)}


@router.get("/directory")
def directory(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.status == "active")
                      .order_by(Employee.first_name, Employee.last_name)).all()
    return [_card(e) for e in rows]


# ---------- documents ----------

SIGNATURES = (
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"PK\x03\x04", "application/octet-stream", None),  # .docx / .xlsx (zip)
)
OFFICE = {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def _file_type(raw: bytes, filename: str) -> tuple[str, str]:
    """The real type, from the file's first bytes (not from what the browser says)."""
    for magic, content_type, ext in SIGNATURES:
        if raw.startswith(magic):
            if ext is None:
                ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
                if ext not in OFFICE:
                    break
                return OFFICE[ext], ext
            return content_type, ext
    raise problem(415, "file_type")


def _safe_name(filename: str, ext: str) -> str:
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    stem = re.sub(r"[^A-Za-z0-9 ._-]+", "", stem).strip(" .")[:100] or "document"
    return stem + ext


def doc_out(d: Document) -> dict:
    return {"id": str(d.id), "employee_id": str(d.employee_id), "name": d.name, "kind": d.kind, "filename": d.filename,
            "size": d.size, "shared_with_employee": d.shared_with_employee, "user_name": d.user_name,
            "created_at": d.created_at.isoformat()}


def _own_or_managed(db: Session, person: Person, employee_id: uuid.UUID) -> Employee:
    if person.can_manage:
        return get_employee(db, person, employee_id)
    mine = my_employee(db, person)
    if mine is None or mine.id != employee_id:
        raise problem(404, "not_found", "employee_id")
    return mine


@router.get("/employees/{employee_id}/documents")
def list_documents(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    employee = _own_or_managed(db, person, employee_id)
    query = select(Document).where(Document.employee_id == employee.id)
    if not person.can_manage:
        query = query.where(Document.shared_with_employee.is_(True))
    return [doc_out(d) for d in db.scalars(query.order_by(Document.created_at.desc()))]


@router.post("/employees/{employee_id}/documents", status_code=201)
async def upload_document(employee_id: uuid.UUID, request: Request,
                          name: str = Query(min_length=1, max_length=120),
                          kind: Literal["contract", "id", "certificate", "cv", "other"] = "other",
                          filename: str = Query(default="document", max_length=200), shared: bool = False,
                          person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The file is the request body."""
    employee = get_employee(db, person, employee_id)
    raw = await request.body()
    if not raw:
        raise problem(422, "file_empty")
    if len(raw) > MAX_FILE:
        raise problem(413, "file_too_big")
    content_type, ext = _file_type(raw, filename)
    document = Document(org_id=person.org_id, employee_id=employee.id, name=name.strip(), kind=kind,
                        filename=_safe_name(filename, ext), content_type=content_type, size=len(raw), data=raw,
                        shared_with_employee=shared, user_name=who(person))
    db.add(document)
    db.commit()
    return doc_out(document)


def _document(db: Session, person: Person, document_id: uuid.UUID) -> Document:
    d = db.scalar(select(Document).where(Document.id == document_id, Document.org_id == person.org_id))
    if d is None:
        raise problem(404, "not_found")
    if not person.can_manage:
        mine = my_employee(db, person)
        if mine is None or mine.id != d.employee_id or not d.shared_with_employee:
            raise problem(404, "not_found")
    return d


@router.get("/documents/{document_id}")
def download_document(document_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    d = _document(db, person, document_id)
    viewed(db, person, d.employee_id, "documents")
    return Response(d.data, media_type=d.content_type, headers={
        "Content-Disposition": f'attachment; filename="{d.filename}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


class DocumentPatch(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["contract", "id", "certificate", "cv", "other"]
    shared_with_employee: bool


@router.patch("/documents/{document_id}")
def update_document(document_id: uuid.UUID, data: DocumentPatch, person: Person = Depends(manager),
                    db: Session = Depends(tenant_db)):
    d = _document(db, person, document_id)
    d.name, d.kind, d.shared_with_employee = data.name.strip(), data.kind, data.shared_with_employee
    db.commit()
    return doc_out(d)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    db.delete(_document(db, person, document_id))
    db.commit()


# ---------- checklists ----------

class ItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    assignee: Literal["hr", "manager", "employee"] = "hr"
    days: int = Field(default=0, ge=-365, le=365)


class ChecklistIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["onboarding", "offboarding"]
    automatic: bool = True  # starts by itself for everyone joining (or leaving)
    items: list[ItemIn] = Field(default_factory=list, max_length=100)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def checklist_out(c: Checklist) -> dict:
    return {"id": str(c.id), "name": c.name, "kind": c.kind, "automatic": c.automatic,
            "items": [{"title": i.title, "assignee": i.assignee, "days": i.days} for i in c.items]}


@router.get("/checklists")
def list_checklists(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Checklist).where(Checklist.org_id == person.org_id).order_by(Checklist.kind, Checklist.name))
    return [checklist_out(c) for c in rows]


def _checklist(db: Session, person: Person, checklist_id: uuid.UUID) -> Checklist:
    c = db.scalar(select(Checklist).where(Checklist.id == checklist_id, Checklist.org_id == person.org_id))
    if c is None:
        raise problem(404, "not_found", "checklist_id")
    return c


def _fill(person: Person, c: Checklist, data: ChecklistIn) -> None:
    c.name, c.kind, c.automatic = data.name, data.kind, data.automatic
    c.items.clear()
    for i, item in enumerate(data.items):
        c.items.append(ChecklistItem(org_id=person.org_id, position=i, title=item.title.strip(), assignee=item.assignee,
                                     days=item.days))


def _name_taken(db: Session, person: Person, name: str, exclude=None) -> bool:
    query = select(Checklist.id).where(Checklist.org_id == person.org_id, Checklist.name == name)
    if exclude is not None:
        query = query.where(Checklist.id != exclude)
    return db.scalar(query) is not None


@router.post("/checklists", status_code=201)
def create_checklist(data: ChecklistIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _name_taken(db, person, data.name):
        raise problem(409, "name_taken", "name")
    c = Checklist(org_id=person.org_id)
    _fill(person, c, data)
    db.add(c)
    db.commit()
    return checklist_out(c)


@router.put("/checklists/{checklist_id}")
def update_checklist(checklist_id: uuid.UUID, data: ChecklistIn, person: Person = Depends(manager),
                     db: Session = Depends(tenant_db)):
    c = _checklist(db, person, checklist_id)
    if _name_taken(db, person, data.name, exclude=c.id):
        raise problem(409, "name_taken", "name")
    _fill(person, c, data)
    db.commit()
    return checklist_out(c)


@router.delete("/checklists/{checklist_id}", status_code=204)
def delete_checklist(checklist_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    db.delete(_checklist(db, person, checklist_id))
    db.commit()


# ---------- tasks ----------

def task_out(t: Task) -> dict:
    return {"id": str(t.id), "employee_id": str(t.employee_id), "employee": t.employee.full_name, "kind": t.kind,
            "title": t.title, "assignee": t.assignee, "due_date": t.due_date.isoformat() if t.due_date else None,
            "done": t.done_at is not None, "done_at": t.done_at.isoformat() if t.done_at else None,
            "done_by": t.done_by, "checklist_id": str(t.checklist_id) if t.checklist_id else None, "overdue": t.done_at is None and t.due_date is not None and t.due_date < today()}


class StartIn(BaseModel):
    checklist_id: uuid.UUID
    start: date | None = None  # empty: the hiring date (joining) or the last day / today (leaving)


@router.post("/employees/{employee_id}/checklists", status_code=201)
def start_checklist(employee_id: uuid.UUID, data: StartIn, person: Person = Depends(manager),
                    db: Session = Depends(tenant_db)):
    employee = get_employee(db, person, employee_id)
    c = _checklist(db, person, data.checklist_id)
    already = db.scalars(select(Task).where(Task.employee_id == employee.id, Task.checklist_id == c.id)).all()
    if already:
        # Started already (by itself when they joined or left, or by hand): once per person.
        order = {item.title: i for i, item in enumerate(c.items)}
        return [task_out(t) for t in sorted(already, key=lambda t: (order.get(t.title, len(order)), t.title))]
    base = data.start or (employee.hire_date if c.kind == "onboarding" else (employee.left_on or today()))
    made = checklists.add(db, employee, c, who(person), base)
    checklists.tell(db, employee, c.kind, made)
    db.commit()
    return [task_out(t) for t in made]


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    assignee: Literal["hr", "manager", "employee"] = "hr"
    due_date: date | None = None


@router.post("/employees/{employee_id}/tasks", status_code=201)
def add_task(employee_id: uuid.UUID, data: TaskIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    employee = get_employee(db, person, employee_id)
    t = Task(org_id=person.org_id, employee_id=employee.id, kind="other", title=data.title.strip(),
             assignee=data.assignee, due_date=data.due_date, created_by=who(person))
    db.add(t)
    db.commit()
    return task_out(t)


@router.get("/employees/{employee_id}/tasks")
def employee_tasks(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    employee = _own_or_managed(db, person, employee_id)
    query = select(Task).where(Task.employee_id == employee.id)
    if not person.can_manage:
        query = query.where(Task.assignee == "employee")
    return [task_out(t) for t in db.scalars(query.order_by(Task.done_at.is_not(None), Task.due_date, Task.created_at))]


@router.get("/tasks")
def open_tasks(assignee: Literal["hr", "manager", "employee", "all"] = "all", person: Person = Depends(manager),
               db: Session = Depends(tenant_db)):
    """Everything not done yet, soonest first."""
    query = select(Task).where(Task.org_id == person.org_id, Task.done_at.is_(None))
    if assignee != "all":
        query = query.where(Task.assignee == assignee)
    return [task_out(t) for t in db.scalars(query.order_by(Task.due_date.is_(None), Task.due_date).limit(500))]


@router.post("/tasks/{task_id}/{action}")
def tick_task(task_id: uuid.UUID, action: Literal["done", "undo"], person: Person = Depends(current_person),
              db: Session = Depends(tenant_db)):
    t = db.scalar(select(Task).where(Task.id == task_id, Task.org_id == person.org_id))
    if t is None:
        raise problem(404, "not_found")
    if not person.can_manage:
        mine = my_employee(db, person)
        if mine is None or mine.id != t.employee_id or t.assignee != "employee":
            raise problem(404, "not_found")
    if action == "done":
        t.done_at, t.done_by = t.done_at or utcnow(), t.done_by or who(person)
    else:
        t.done_at, t.done_by = None, None
    db.commit()
    return task_out(t)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    t = db.scalar(select(Task).where(Task.id == task_id, Task.org_id == person.org_id))
    if t is not None:
        db.delete(t)
        db.commit()
