"""Approvals: who approves bills, purchase orders, bill payments and expenses, from an amount up, step by step.

The one who asks (writes the bill, asks to pay) never approves it themselves; each step is a role (owners, owners and
administrators, anyone who keeps the books) or a named person. A step's approver may also send it back with a reason:
it is asked again from the start. Bills and purchase orders stay drafts until approved; a payment or an expense waiting
for approval is kept as asked and made when the last step approves it.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Approval, ApprovalRule, utcnow
from ..service import audit, clean, problem
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")
Kind = Literal["bill", "purchase_order", "bill_payment", "expense"]
ROLES = ("owner", "admin", "manager")


def _rule(db: Session, org_id: uuid.UUID, kind: str, amount: int) -> ApprovalRule | None:
    return db.scalar(select(ApprovalRule).where(ApprovalRule.org_id == org_id, ApprovalRule.kind == kind,
                                                ApprovalRule.is_active.is_(True), ApprovalRule.min_amount <= amount)
                     .order_by(ApprovalRule.min_amount.desc()).limit(1))


def may_take(person: Person, step: dict) -> bool:
    if step.get("email"):
        return person.email.lower() == str(step["email"]).lower()
    role = step.get("role")
    if role == "owner":
        return person.role == "owner"
    if role == "admin":
        return person.role in ("owner", "admin")
    return bool(person.can_manage)  # "manager": anyone who keeps the books


def step_name(step: dict) -> str:
    return step.get("name") or step.get("email") or {"owner": "An owner", "admin": "An owner or administrator",
                                                     "manager": "A bookkeeper"}.get(step.get("role", ""), "Someone")


def approval_out(a: Approval, person: Person | None = None) -> dict:
    waiting = a.steps[a.step] if a.status == "waiting" and a.step < len(a.steps) else None
    return {"id": str(a.id), "kind": a.kind, "doc_id": str(a.doc_id) if a.doc_id else None, "label": a.label, "amount": a.amount,
            "status": a.status, "step": a.step, "steps": [step_name(x) for x in a.steps],
            "waiting_for": step_name(waiting) if waiting else None, "requested_by": a.requested_name, "history": a.history,
            "can_approve": bool(person and waiting and may_take(person, waiting) and person.email.lower() != a.requested_by),
            "created_at": a.created_at.isoformat() if a.created_at else None}


def current(db: Session, org_id: uuid.UUID, kind: str, doc_id: uuid.UUID) -> Approval | None:
    return db.scalar(select(Approval).where(Approval.org_id == org_id, Approval.kind == kind, Approval.doc_id == doc_id)
                     .order_by(Approval.created_at.desc()).limit(1))


def approvers(db: Session, org_id: uuid.UUID, step: dict) -> list[str]:
    """The emails of who may approve a step: the person named, or everyone of the business using Nezal Finance with
    that role."""
    from ..models import Member

    if step.get("email"):
        return [str(step["email"]).lower()]
    role = step.get("role")
    q = select(Member).where(Member.org_id == org_id, Member.is_active.is_(True))
    people = db.scalars(q).all()
    if role == "owner":
        return [m.email for m in people if m.role == "owner"]
    if role == "admin":
        return [m.email for m in people if m.role in ("owner", "admin")]
    return [m.email for m in people if m.role in ("owner", "admin") or m.app_role == "manager"]


def _notify(db: Session, person: Person, a: Approval) -> None:
    """Who may approve the next step gets an email (the person who asked never does)."""
    from .. import notify

    if a.status != "waiting" or a.step >= len(a.steps):
        return
    for email in approvers(db, a.org_id, a.steps[a.step]):
        if email == a.requested_by:
            continue
        notify.queue(db, a.org_id, email, f"To approve: {a.label}",
                     f"{a.requested_name} asks for your approval: {a.label} ({a.amount:,}).\nOpen Nezal Finance, Approvals, to approve it "
                     "or send it back.", "approval", f"approval:{a.id}:{a.step}:{email}"[:160])


def _take(db: Session, person: Person, a: Approval) -> bool:
    """The person approves the current step. True when it was the last one."""
    step = a.steps[a.step]
    if person.email.lower() == a.requested_by:
        raise problem(409, "approve_other_person")
    if not may_take(person, step):
        raise problem(403, "not_your_step", waiting_for=step_name(step))
    a.history = [*a.history, {"step": a.step, "by": who(person), "email": person.email, "at": utcnow().isoformat(), "action": "approved"}]
    a.step += 1
    if a.step >= len(a.steps):
        a.status = "approved"
        audit(db, person.org_id, person.email, who(person), "approval.approved", a.label, amount=a.amount, kind=a.kind,
              ref="/api/approvals?show=all", id=str(a.id), doc_id=str(a.doc_id) if a.doc_id else None)
        return True
    _notify(db, person, a)
    return False


def check_and_record(db: Session, person: Person, kind: str, doc_id: uuid.UUID | None, amount: int, label: str,
                     payload: dict | None = None) -> bool:
    """May this go ahead now? True when no rule applies or its last step was just approved. Otherwise it waits: asked
    (the first time, or after being sent back), or one more step approved by this person."""
    if db.info.get("approved_now"):
        return True
    rule = _rule(db, person.org_id, kind, amount)
    if rule is None or not rule.steps:
        return True
    a = current(db, person.org_id, kind, doc_id) if doc_id else None
    if a is not None and a.status == "approved":
        return True
    if a is None or a.status == "sent_back" or a.amount != amount:
        a = Approval(org_id=person.org_id, kind=kind, doc_id=doc_id, label=label[:200], amount=amount, payload=payload or {},
                     steps=list(rule.steps), step=0, status="waiting", requested_by=person.email.lower(),
                     requested_name=who(person)[:120], history=[])
        db.add(a)
        db.flush()
        audit(db, person.org_id, person.email, who(person), "approval.asked", label, amount=amount, kind=kind,
              ref="/api/approvals?show=waiting", id=str(a.id), waiting_for=step_name(a.steps[0]))
        _notify(db, person, a)
        return False
    return _take(db, person, a)


def waiting_response(a: Approval, person: Person) -> JSONResponse:
    return JSONResponse(status_code=202, content={"approval": approval_out(a, person)})


# ---------- the approvals ----------

@router.get("/approvals")
def approvals(show: Literal["mine", "waiting", "all"] = "mine", person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """mine: waiting for this person's approval; waiting: all that wait; all: the latest 300."""
    q = select(Approval).where(Approval.org_id == person.org_id)
    if show != "all":
        q = q.where(Approval.status == "waiting")
    rows = [approval_out(a, person) for a in db.scalars(q.order_by(Approval.created_at.desc()).limit(300))]
    if show == "mine":
        rows = [r for r in rows if r["can_approve"]]
    return rows


@router.get("/approvals/count")
def approvals_count(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """How many wait for this person's approval (the number beside Approvals in the menu)."""
    rows = db.scalars(select(Approval).where(Approval.org_id == person.org_id, Approval.status == "waiting").limit(500)).all()
    return {"mine": sum(1 for a in rows if approval_out(a, person)["can_approve"]), "waiting": len(rows)}


def _approval(db: Session, person: Person, approval_id: uuid.UUID) -> Approval:
    a = db.scalar(select(Approval).where(Approval.id == approval_id, Approval.org_id == person.org_id).with_for_update())
    if a is None:
        raise problem(404, "not_found")
    if a.status != "waiting":
        raise problem(409, "not_waiting")
    return a


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """This step approved; the last step makes it happen (the bill posted, the purchase order open, the payment or
    expense made)."""
    a = _approval(db, person, approval_id)
    if a.kind == "bill":
        from .documents import approve as approve_doc

        out = approve_doc("bills", a.doc_id, person, db)
        return out if isinstance(out, JSONResponse) else {"approval": approval_out(a, person), "result": out}
    if a.kind == "purchase_order":
        from .orders import change_status, StatusIn

        out = change_status(a.doc_id, StatusIn(status="open"), person, db)
        return {"approval": approval_out(a, person), "result": out}
    done = _take(db, person, a)
    if not done:
        audit(db, person.org_id, person.email, who(person), "approval.step", a.label, step=a.step)
        db.commit()
        return {"approval": approval_out(a, person)}
    db.info["approved_now"] = True
    try:
        if a.kind == "bill_payment":
            from .documents import PayIn, pay

            result = pay("bills", uuid.UUID(a.payload["bill_id"]), PayIn(**a.payload["data"]), person, db)
        else:
            from .journals import ExpenseIn, add_expense

            result = add_expense(ExpenseIn(**a.payload["data"]), person, db)
    finally:
        db.info.pop("approved_now", None)
    return {"approval": approval_out(a, person), "result": result}


class SendBackIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/approvals/{approval_id}/send-back")
def send_back(approval_id: uuid.UUID, data: SendBackIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    a = _approval(db, person, approval_id)
    step = a.steps[a.step]
    if not may_take(person, step):
        raise problem(403, "not_your_step", waiting_for=step_name(step))
    a.status = "sent_back"
    a.history = [*a.history, {"step": a.step, "by": who(person), "email": person.email, "at": utcnow().isoformat(),
                              "action": "sent_back", "reason": data.reason.strip()}]
    audit(db, person.org_id, person.email, who(person), "approval.sent_back", a.label, reason=data.reason.strip(),
          id=str(a.id), kind=a.kind)
    db.commit()
    return approval_out(a, person)


# ---------- the rules ----------

class StepIn(BaseModel):
    role: Literal["owner", "admin", "manager"] | None = None
    email: str | None = Field(default=None, max_length=254)
    name: str | None = Field(default=None, max_length=120)


class RuleIn(BaseModel):
    kind: Kind
    min_amount: int = Field(default=0, ge=0, le=10**14)
    steps: list[StepIn] = Field(min_length=1, max_length=6)
    is_active: bool = True


def rule_out(r: ApprovalRule) -> dict:
    return {"id": str(r.id), "kind": r.kind, "min_amount": r.min_amount, "steps": r.steps, "is_active": r.is_active,
            "names": [step_name(x) for x in r.steps]}


def _owners(person: Person) -> None:
    if person.role not in ("owner", "admin"):
        raise problem(403, "owners_only")


@router.get("/approval-rules")
def rules(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [rule_out(r) for r in db.scalars(select(ApprovalRule).where(ApprovalRule.org_id == person.org_id)
                                            .order_by(ApprovalRule.kind, ApprovalRule.min_amount))]


def _steps(data: RuleIn) -> list[dict]:
    from ..service import EMAIL

    out = []
    for i, s in enumerate(data.steps):
        email = (clean(s.email) or "").lower() or None
        if bool(email) == bool(s.role):
            raise problem(422, "step_role_or_email", f"steps.{i}")
        if email and not EMAIL.match(email):
            raise problem(422, "invalid", f"steps.{i}.email")
        out.append({"email": email, "name": clean(s.name)} if email else {"role": s.role})
    emails = [x["email"] for x in out if x.get("email")]
    if len(emails) != len(set(emails)):
        raise problem(422, "same_person_twice", "steps")
    return out


@router.post("/approval-rules", status_code=201)
def add_rule(data: RuleIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    _owners(person)
    r = ApprovalRule(org_id=person.org_id, kind=data.kind, min_amount=data.min_amount, steps=_steps(data), is_active=data.is_active)
    db.add(r)
    audit(db, person.org_id, person.email, who(person), "approval_rule.saved", data.kind, min_amount=data.min_amount)
    db.commit()
    return rule_out(r)


@router.put("/approval-rules/{rule_id}")
def edit_rule(rule_id: uuid.UUID, data: RuleIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    _owners(person)
    r = db.get(ApprovalRule, rule_id)
    if r is None or r.org_id != person.org_id:
        raise problem(404, "not_found")
    r.kind, r.min_amount, r.steps, r.is_active = data.kind, data.min_amount, _steps(data), data.is_active
    audit(db, person.org_id, person.email, who(person), "approval_rule.saved", data.kind, min_amount=data.min_amount)
    db.commit()
    return rule_out(r)


@router.delete("/approval-rules/{rule_id}", status_code=204)
def remove_rule(rule_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    from fastapi.responses import Response

    _owners(person)
    r = db.get(ApprovalRule, rule_id)
    if r is None or r.org_id != person.org_id:
        raise problem(404, "not_found")
    db.delete(r)
    db.commit()
    return Response(status_code=204)
