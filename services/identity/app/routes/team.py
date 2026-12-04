"""/team: a business's owners and administrators manage who can use its applications.

Rules:
- owners and administrators invite cashiers (staff); only owners invite or name administrators
  and owners, and only owners change roles;
- administrators remove staff; owners remove anyone except the last owner; nobody removes themselves;
- removing someone ends their sessions for this business (their product sessions end within
  the 15-minute token lifetime, and sign-in is refused from then on);
- administrators and staff open only the applications they were given (owners open all); the
  others are not shown to them, and signing in to them is refused. Administrators set them
  for staff, owners for everyone.
"""

import uuid

from email_validator import EmailNotValidError, validate_email
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import billing, events, i18n
from ..db import get_db
from .. import catalog
from ..models import ROLES, Invitation, Membership, User, UserSession, utcnow
from ..services import audit, invite
from ..web import check_csrf, current_session, redirect, render

router = APIRouter(prefix="/team")
NOTICES = {"company", "group", "invited", "role", "removed", "revoked", "applications", "timezone"}


def _applications(org) -> list[dict]:
    """The applications this business has now, to give to people."""
    return [{"code": s.application_code, "name": s.application.name, "self_service": s.application_code in catalog.SELF_SERVICE}
            for s in sorted(org.subscriptions, key=lambda x: x.application_code) if s.is_current()]


def _chosen(org, codes: list[str], managed: list[str] | None = None) -> str:
    """"hr:manager,pos": the applications given, and which of them the person manages."""
    known = {a["code"] for a in _applications(org)}
    given = sorted({c for c in codes if c in known})
    return ",".join(f"{c}:manager" if c in (managed or []) else c for c in given)


def _manager(request: Request, db: Session) -> tuple:
    session = current_session(request, db)
    if session is None:
        raise HTTPException(status_code=303, headers={"Location": "/login?next=/team"})
    membership = db.scalar(select(Membership).where(Membership.user_id == session.user_id,
                                                    Membership.organization_id == session.organization_id))
    if membership is None or membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=404)
    return session, membership


def _owners(db: Session, organization_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(Membership).where(
        Membership.organization_id == organization_id, Membership.role == "owner"))


def _page(request: Request, db: Session, me: Membership, status_code: int = 200, error: str | None = None, **form):
    members = db.scalars(select(Membership).where(Membership.organization_id == me.organization_id,
                                                  Membership.role != "student")  # students are kept in Campus
                         .order_by(Membership.created_at)).all()
    now = utcnow()
    invitations = db.scalars(select(Invitation).where(
        Invitation.organization_id == me.organization_id, Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None), Invitation.expires_at > now).order_by(Invitation.created_at.desc())).all()
    notice = request.query_params.get("notice")
    parents, children = _group_choices(db, me)
    return render(request, "team.html", status_code, me=me, org=me.organization, members=members, group_parents=parents,
                  group_children=children,
                  invitations=invitations, notice=notice if notice in NOTICES else None, error=error,
                  owners=_owners(db, me.organization_id), form=form, applications=_applications(me.organization),
                  zones=_zones(), pricing=billing.estimate(db, me.organization))


def _zones() -> list[str]:
    from .. import calendar as cal

    return cal.ZONES


@router.post("/timezone")
def team_timezone(request: Request, db: Session = Depends(get_db), timezone: str = Form(""), csrf: str = Form("")):
    """The company's time zone (calendar times are entered and shown in it). Owners only."""
    check_csrf(request, csrf)
    session, me = _manager(request, db)
    if me.role != "owner":
        return _page(request, db, me, 403, "team.error.owners_only")
    if timezone not in _zones():
        raise HTTPException(status_code=400)
    me.organization.timezone = timezone
    audit(db, session.user, "team.timezone", me.organization.slug, timezone=timezone)
    db.commit()
    return redirect("/team?notice=timezone")


def _owned(db: Session, user_id) -> list:
    from ..models import Organization

    return db.scalars(select(Organization).join(Membership, Membership.organization_id == Organization.id)
                      .where(Membership.user_id == user_id, Membership.role == "owner").order_by(Organization.name)).all()


def _group_choices(db: Session, me: Membership) -> tuple[list, list]:
    """The companies this one may join as its parent (owned by the same person, not in a group themselves), and the
    companies already in this one's group."""
    from ..models import Organization

    if me.role != "owner":
        return [], []
    org = me.organization
    children = db.scalars(select(Organization).where(Organization.group_parent_id == org.id).order_by(Organization.name)).all()
    if children:
        return [], children  # a parent is not in another group (one level)
    parents = [o for o in _owned(db, me.user_id) if o.id != org.id and o.group_parent_id is None]
    return parents, children


@router.post("/group")
def team_group(request: Request, db: Session = Depends(get_db), parent: str = Form(""), csrf: str = Form("")):
    """This company joins (or leaves) the group of another company the same owner owns: its figures are then
    consolidated in that company's reports."""
    from ..events import tell_group
    from ..models import Organization

    check_csrf(request, csrf)
    session, me = _manager(request, db)
    if me.role != "owner":
        return _page(request, db, me, 403, "team.error.owners_only")
    org = me.organization
    before = db.get(Organization, org.group_parent_id) if org.group_parent_id else None
    if parent:
        allowed, _children = _group_choices(db, me)
        target = next((o for o in allowed if str(o.id) == parent), None)
        if target is None:
            return _page(request, db, me, 422, "team.error.group")
        org.group_parent_id = target.id
    else:
        org.group_parent_id = None
    db.flush()
    for p in {x for x in (before, db.get(Organization, org.group_parent_id) if org.group_parent_id else None) if x is not None}:
        tell_group(db, p)
    audit(db, session.user, "team.group", org.slug, parent=parent or None)
    db.commit()
    return redirect("/team?notice=group")


@router.post("/company")
def team_company(request: Request, db: Session = Depends(get_db), name: str = Form(""), tin: str = Form(""),
                 address: str = Form(""), phone: str = Form(""), email: str = Form(""), payment_details: str = Form(""),
                 csrf: str = Form("")):
    """The company profile, kept here once and shared with every Nezal application. Owners only."""
    from ..events import tell_company

    check_csrf(request, csrf)
    session, me = _manager(request, db)
    if me.role != "owner":
        return _page(request, db, me, 403, "team.error.owners_only")
    org = me.organization
    name = " ".join(name.split())[:160]
    if len(name) < 2:
        return _page(request, db, me, 422, "team.error.company_name")
    address_email = email.strip().lower()[:254] or None
    if address_email:
        try:
            address_email = validate_email(address_email, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            return _page(request, db, me, 422, "team.error.company_email")
    org.name, org.tin = name, tin.strip()[:20] or None
    org.billing_address, org.phone = address.strip()[:300] or None, phone.strip()[:30] or None
    org.email, org.payment_details = address_email, payment_details.strip()[:500] or None
    tell_company(db, org)
    audit(db, session.user, "team.company", org.slug, name=org.name)
    db.commit()
    return redirect("/team?notice=company")


@router.get("")
def team_page(request: Request, db: Session = Depends(get_db)):
    _, me = _manager(request, db)
    return _page(request, db, me)


@router.post("/invite")
def team_invite(request: Request, db: Session = Depends(get_db), full_name: str = Form(""), email: str = Form(""),
                role: str = Form("member"), csrf: str = Form(""),
                applications: Annotated[list[str], Form()] = [], managed: Annotated[list[str], Form()] = []):
    check_csrf(request, csrf)
    session, me = _manager(request, db)
    form = {"full_name": full_name.strip()[:120], "email": email.strip(), "role": role, "applications": applications}
    if role not in ROLES:
        role = "member"
    if role != "member" and me.role != "owner":
        return _page(request, db, me, 403, "team.error.owners_only", **form)
    if not form["full_name"]:
        return _page(request, db, me, 400, "team.error.name", **form)
    chosen = "" if role == "owner" else _chosen(me.organization, applications, managed if role == "member" else [])
    if role != "owner" and not chosen:
        return _page(request, db, me, 400, "team.error.no_application", **form)
    try:
        address = validate_email(form["email"], check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return _page(request, db, me, 400, "team.error.email", **form)
    already = db.scalar(select(Membership).join(User, User.id == Membership.user_id).where(
        Membership.organization_id == me.organization_id, func.lower(User.email) == address))
    if already is not None:
        return _page(request, db, me, 409, "team.error.member", **form)
    invite(db, me.organization, address, form["full_name"], role, session.user, locale=i18n.pick_language(request),
           applications=chosen)
    audit(db, session.user, "team.invite", me.organization.slug, email=address, role=role, applications=chosen)
    db.commit()
    return redirect("/team?notice=invited")


def _target(db: Session, me: Membership, membership_id: uuid.UUID) -> Membership:
    target = db.scalar(select(Membership).where(Membership.id == membership_id,
                                                Membership.organization_id == me.organization_id))
    if target is None or target.role == "student":  # students are managed from Campus
        raise HTTPException(status_code=404)
    return target


@router.post("/{membership_id}/role")
def team_role(request: Request, membership_id: uuid.UUID, db: Session = Depends(get_db), role: str = Form(""),
              csrf: str = Form("")):
    check_csrf(request, csrf)
    session, me = _manager(request, db)
    target = _target(db, me, membership_id)
    if me.role != "owner" or role not in ROLES:
        return _page(request, db, me, 403, "team.error.owners_only")
    if target.role == "owner" and role != "owner" and _owners(db, me.organization_id) <= 1:
        return _page(request, db, me, 409, "team.error.last_owner")
    target.role = role
    audit(db, session.user, "team.role", me.organization.slug, email=target.user.email, role=role)
    db.commit()
    return redirect("/team?notice=role")


@router.post("/{membership_id}/applications")
def team_applications(request: Request, membership_id: uuid.UUID, db: Session = Depends(get_db),
                      csrf: str = Form(""), applications: Annotated[list[str], Form()] = [],
                      managed: Annotated[list[str], Form()] = []):
    check_csrf(request, csrf)
    session, me = _manager(request, db)
    target = _target(db, me, membership_id)
    if target.role == "owner":
        return redirect("/team")  # owners open every application
    if me.role != "owner" and target.role != "member":
        return _page(request, db, me, 403, "team.error.owners_only")
    chosen = _chosen(me.organization, applications, managed if target.role == "member" else [])
    if not chosen:
        return _page(request, db, me, 400, "team.error.no_application")
    if chosen != target.applications:
        target.applications = chosen
        audit(db, session.user, "team.applications", me.organization.slug, email=target.user.email,
              applications=chosen)
        events.tell_access(db, target)
        db.commit()
    return redirect("/team?notice=applications")


@router.post("/{membership_id}/remove")
def team_remove(request: Request, membership_id: uuid.UUID, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session, me = _manager(request, db)
    target = _target(db, me, membership_id)
    if target.id == me.id:
        return _page(request, db, me, 409, "team.error.self")
    if me.role != "owner" and target.role != "member":
        return _page(request, db, me, 403, "team.error.owners_only")
    if target.role == "owner" and _owners(db, me.organization_id) <= 1:
        return _page(request, db, me, 409, "team.error.last_owner")
    for other in db.scalars(select(UserSession).where(UserSession.user_id == target.user_id,
                                                      UserSession.organization_id == me.organization_id,
                                                      UserSession.revoked_at.is_(None))):
        other.revoked_at = utcnow()
    audit(db, session.user, "team.remove", me.organization.slug, email=target.user.email, role=target.role)
    events.tell_access(db, target, removed=True)
    db.delete(target)
    db.commit()
    return redirect("/team?notice=removed")


@router.post("/invitations/{invitation_id}/revoke")
def team_revoke(request: Request, invitation_id: uuid.UUID, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session, me = _manager(request, db)
    invitation = db.scalar(select(Invitation).where(Invitation.id == invitation_id,
                                                    Invitation.organization_id == me.organization_id))
    if invitation is None:
        raise HTTPException(status_code=404)
    if me.role != "owner" and invitation.role != "member":
        return _page(request, db, me, 403, "team.error.owners_only")
    invitation.revoked_at = utcnow()
    audit(db, session.user, "team.revoke", me.organization.slug, email=invitation.email)
    db.commit()
    return redirect("/team?notice=revoked")
