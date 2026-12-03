"""Portfolios: projects watched together, each with its status, progress, owner, dates and latest update."""

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import COLORS, Portfolio, PortfolioProject
from ..service import get_project, me, problem, project_out, project_progress, visible_projects
from .api import tenant_db

router = APIRouter(prefix="/api")


class PortfolioIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    owner_email: str | None = Field(default=None, max_length=254)


class ProjectRef(BaseModel):
    project_id: uuid.UUID


def _portfolio(db: Session, person: Person, portfolio_id: uuid.UUID) -> Portfolio:
    p = db.get(Portfolio, portfolio_id)
    if p is None or p.org_id != person.org_id:
        raise problem(404, "not_found")
    return p


def _out(db: Session, person: Person, pf: Portfolio, with_projects: bool = True) -> dict:
    visible = {p.id: p for p in visible_projects(db, person)}
    ids = [pid for pid in db.scalars(select(PortfolioProject.project_id).where(PortfolioProject.portfolio_id == pf.id)
                                     .order_by(PortfolioProject.position)) if pid in visible]
    progress = project_progress(db, ids)
    rows = [project_out(db, visible[i], progress) for i in ids]
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("on_track", "at_risk", "off_track", "on_hold", "complete")}
    total = sum(progress[i]["total"] for i in ids)
    out = {"id": str(pf.id), "name": pf.name, "color": pf.color, "owner_email": pf.owner_email, "count": len(ids),
           "status_counts": {**counts, "no_update": sum(1 for r in rows if not r["status"])},
           "progress": round(100 * sum(progress[i]["done"] for i in ids) / total) if total else 0}
    if with_projects:
        out["projects"] = rows
    return out


@router.get("/portfolios")
def list_portfolios(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Portfolio).where(Portfolio.org_id == person.org_id).order_by(Portfolio.position, Portfolio.name))
    return [_out(db, person, p, False) for p in rows]


@router.post("/portfolios", status_code=201)
def add_portfolio(data: PortfolioIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    n = db.scalar(select(func.count()).select_from(Portfolio).where(Portfolio.org_id == person.org_id)) or 0
    pf = Portfolio(org_id=person.org_id, name=data.name.strip(), color=data.color or COLORS[(n * 5 + 2) % len(COLORS)],
                   owner_email=(data.owner_email or me(person)).lower(), position=n)
    db.add(pf)
    db.commit()
    return _out(db, person, pf)


@router.get("/portfolios/{portfolio_id}")
def get_portfolio(portfolio_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return _out(db, person, _portfolio(db, person, portfolio_id))


@router.put("/portfolios/{portfolio_id}")
def edit_portfolio(portfolio_id: uuid.UUID, data: PortfolioIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    pf = _portfolio(db, person, portfolio_id)
    if not person.can_manage and pf.owner_email != me(person):
        raise problem(403, "portfolio_owner_only")
    pf.name = data.name.strip()
    if data.color:
        pf.color = data.color
    if data.owner_email:
        pf.owner_email = data.owner_email.lower()
    db.commit()
    return _out(db, person, pf)


@router.delete("/portfolios/{portfolio_id}", status_code=204)
def delete_portfolio(portfolio_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    pf = _portfolio(db, person, portfolio_id)
    if not person.can_manage and pf.owner_email != me(person):
        raise problem(403, "portfolio_owner_only")
    db.delete(pf)
    db.commit()


@router.post("/portfolios/{portfolio_id}/projects")
def add_to_portfolio(portfolio_id: uuid.UUID, data: ProjectRef, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    pf = _portfolio(db, person, portfolio_id)
    p, _ = get_project(db, person, data.project_id)
    if not db.scalar(select(PortfolioProject.id).where(PortfolioProject.portfolio_id == pf.id, PortfolioProject.project_id == p.id)):
        n = db.scalar(select(func.count()).select_from(PortfolioProject).where(PortfolioProject.portfolio_id == pf.id)) or 0
        db.add(PortfolioProject(org_id=pf.org_id, portfolio_id=pf.id, project_id=p.id, position=n))
    db.commit()
    return _out(db, person, pf)


@router.delete("/portfolios/{portfolio_id}/projects/{project_id}")
def remove_from_portfolio(portfolio_id: uuid.UUID, project_id: uuid.UUID, person: Person = Depends(current_person),
                          db: Session = Depends(tenant_db)):
    pf = _portfolio(db, person, portfolio_id)
    for row in db.scalars(select(PortfolioProject).where(PortfolioProject.portfolio_id == pf.id, PortfolioProject.project_id == project_id)):
        db.delete(row)
    db.commit()
    return _out(db, person, pf)


@router.get("/projects-choices")
def project_choices(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [{"id": str(p.id), "name": p.name, "color": p.color} for p in visible_projects(db, person)]


