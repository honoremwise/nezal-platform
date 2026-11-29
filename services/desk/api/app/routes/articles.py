"""Help articles. Everyone signed in reads the published staff articles; agents and administrators write them
and see drafts. Customer articles are shown in the public help centre (routes/public.py)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import richtext
from ..auth import Person, current_person
from ..models import Article, Desk
from ..service import clean
from .api import my_desks, problem, tenant_db, who

router = APIRouter(prefix="/api")


def out(a: Article, full: bool = True) -> dict:
    data = {"id": str(a.id), "title": a.title, "audience": a.audience, "status": a.status,
            "desk_id": str(a.desk_id) if a.desk_id else None, "views": a.views, "helpful": a.helpful,
            "not_helpful": a.not_helpful, "updated_by": a.updated_by, "updated_at": a.updated_at.isoformat(),
            "summary": _summary(a.body)}
    if full:
        data["body"] = richtext.show(a.body)
    return data


def _summary(body: str) -> str:
    text = richtext.words(richtext.without_pictures(body or ""))
    return text[:200] + ("…" if len(text) > 200 else "")


def _writer(db: Session, person: Person) -> bool:
    return person.can_manage or bool(my_desks(db, person))


@router.get("/articles")
def list_articles(q: str = "", person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(Article).where(Article.org_id == person.org_id)
    if not _writer(db, person):
        query = query.where(Article.status == "published", Article.audience.in_(("staff", "all")))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Article.title.ilike(like), Article.body.ilike(like)))
    return [out(a, full=False) for a in db.scalars(query.order_by(Article.status.desc(), Article.title).limit(300))]


def _article(db: Session, person: Person, article_id: uuid.UUID) -> Article:
    a = db.scalar(select(Article).where(Article.id == article_id, Article.org_id == person.org_id))
    if a is None or (not _writer(db, person) and (a.status != "published" or a.audience == "customers")):
        raise problem(404, "not_found")
    return a


@router.get("/articles/{article_id}")
def get_article(article_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = _article(db, person, article_id)
    if a.status == "published":
        a.views += 1
        db.commit()
    return out(a)


class ArticleIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=6_000_000)  # formatted text, pictures inside
    audience: Literal["staff", "customers", "all"] = "all"
    status: Literal["draft", "published"] = "draft"
    desk_id: uuid.UUID | None = None


def _apply(db: Session, person: Person, a: Article, data: ArticleIn) -> None:
    if not _writer(db, person):
        raise problem(403, "agents_only")
    body = richtext.clean(data.body, embedded=True)
    if not clean(data.title):
        raise problem(422, "invalid", "title")
    if richtext.is_empty(body):
        raise problem(422, "invalid", "body")
    if data.desk_id and not db.scalar(select(Desk.id).where(Desk.id == data.desk_id, Desk.org_id == person.org_id)):
        raise problem(422, "invalid", "desk_id")
    a.title, a.body, a.audience, a.status, a.desk_id = clean(data.title), body, data.audience, data.status, data.desk_id
    a.updated_by = who(person)


@router.post("/articles", status_code=201)
def create_article(data: ArticleIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = Article(org_id=person.org_id, views=0, helpful=0, not_helpful=0)
    _apply(db, person, a, data)
    db.add(a)
    db.commit()
    return out(a)


@router.put("/articles/{article_id}")
def update_article(article_id: uuid.UUID, data: ArticleIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = _article(db, person, article_id)
    _apply(db, person, a, data)
    db.commit()
    return out(a)


@router.delete("/articles/{article_id}", status_code=204)
def delete_article(article_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = _article(db, person, article_id)
    if not person.can_manage:
        raise problem(403, "admins_only")
    db.delete(a)
    db.commit()


class VoteIn(BaseModel):
    helpful: bool


@router.post("/articles/{article_id}/vote")
def vote(article_id: uuid.UUID, data: VoteIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = _article(db, person, article_id)
    if data.helpful:
        a.helpful += 1
    else:
        a.not_helpful += 1
    db.commit()
    return {"ok": True}
