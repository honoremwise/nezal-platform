"""Admissions rules shared by the public form and the admissions office.

- An intake takes applications from opens_on to closes_on (the university's own days), once published.
- One application per email address per intake (withdrawn ones excepted).
- Places: admitted, accepted and enrolled applicants take up a programme's places in the intake.
- Each change the applicant should know about sends them an email in the language they applied in.
"""

import secrets
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import notify
from .models import DECIDED, Application, ApplicationFile, Business, Intake, IntakeProgramme, Programme

LOCALES = ("en", "rw", "fr", "sw")


def today_of(business: Business) -> date:
    try:
        return datetime.now(ZoneInfo(business.timezone)).date()
    except (KeyError, ValueError):
        return datetime.now(ZoneInfo("Africa/Kigali")).date()


def is_open(intake: Intake, today: date) -> bool:
    return intake.is_published and intake.opens_on <= today <= intake.closes_on


def taken(db: Session, intake_id: uuid.UUID, programme_id: uuid.UUID, leave_out: uuid.UUID | None = None) -> int:
    query = select(func.count()).select_from(Application).where(
        Application.intake_id == intake_id, Application.admitted_programme_id == programme_id, Application.status.in_(DECIDED))
    if leave_out:
        query = query.where(Application.id != leave_out)
    return db.scalar(query) or 0


def offer(intake: Intake, programme_id: uuid.UUID) -> IntakeProgramme | None:
    return next((p for p in intake.programmes if p.programme_id == programme_id), None)


def new_number(business: Business, intake: Intake) -> str:
    business.application_seq += 1
    return f"APP-{intake.opens_on.year}-{business.application_seq:05d}"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def programme_brief(p: Programme | None) -> dict | None:
    if p is None:
        return None
    return {"id": str(p.id), "code": p.code, "name": p.name, "level": p.level, "duration_years": p.duration_years}


def files_of(db: Session, application_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(ApplicationFile.id, ApplicationFile.filename, ApplicationFile.size, ApplicationFile.content_type,
                             ApplicationFile.requirement)
                      .where(ApplicationFile.application_id == application_id).order_by(ApplicationFile.created_at)).all()
    return [{"id": str(r.id), "name": r.filename, "size": r.size, "type": r.content_type, "requirement": r.requirement}
            for r in rows]


def letter(db: Session, a: Application) -> dict | None:
    """What an admission letter says; only once a place is offered (and not after it was declined)."""
    if a.status not in DECIDED or a.admitted_programme is None:
        return None
    b = db.get(Business, a.org_id)
    p = a.admitted_programme
    return {"university": b.name, "date": (a.decided_at or a.created_at).date().isoformat(), "number": a.number,
            "name": a.full_name, "address": a.address, "programme": programme_brief(p),
            "department": p.department.name, "school": p.department.school.name, "intake": a.intake.name,
            "classes_start_on": a.intake.classes_start_on.isoformat() if a.intake.classes_start_on else None,
            "note": a.decision_note, "intake_note": a.intake.letter_note, "signatory_name": b.signatory_name,
            "signatory_title": b.signatory_title, "status": a.status}


# ---------- emails ----------

MAIL = {
    "received": {
        "en": ("{university}: application {number} received",
               "Dear {name},\n\nWe have received your application {number} for the {intake} intake ({programme}).\n\n"
               "Follow it, and read our answer, at this private link (keep it to yourself):\n{link}"),
        "rw": ("{university}: dosiye {number} yakiriwe",
               "{name},\n\nTwakiriye dosiye yawe {number} yo kwiga mu cyiciro cya {intake} ({programme}).\n\n"
               "Uyikurikirane, unasome igisubizo cyacu, kuri iyi link yawe bwite (ntuyihe undi):\n{link}"),
        "fr": ("{university} : candidature {number} reçue",
               "Bonjour {name},\n\nNous avons bien reçu votre candidature {number} pour la rentrée {intake} ({programme}).\n\n"
               "Suivez-la, et lisez notre réponse, à ce lien personnel (ne le partagez pas) :\n{link}"),
        "sw": ("{university}: maombi {number} yamepokelewa",
               "Habari {name},\n\nTumepokea maombi yako {number} ya udahili wa {intake} ({programme}).\n\n"
               "Yafuatilie, na usome jibu letu, kupitia kiungo hiki cha siri (usimpe mtu mwingine):\n{link}"),
    },
    "admitted": {
        "en": ("{university}: you are offered a place",
               "Dear {name},\n\nGood news: you are offered a place in {programme} for the {intake} intake.\n\n"
               "Open your link to accept the offer and print your admission letter:\n{link}"),
        "rw": ("{university}: wemerewe kwiga",
               "{name},\n\nInkuru nziza: wemerewe kwiga {programme} mu cyiciro cya {intake}.\n\n"
               "Fungura link yawe wemere uwo mwanya kandi ucape ibaruwa ikwemerera:\n{link}"),
        "fr": ("{university} : une place vous est offerte",
               "Bonjour {name},\n\nBonne nouvelle : une place vous est offerte en {programme} pour la rentrée {intake}.\n\n"
               "Ouvrez votre lien pour accepter l'offre et imprimer votre lettre d'admission :\n{link}"),
        "sw": ("{university}: umepewa nafasi",
               "Habari {name},\n\nHabari njema: umepewa nafasi katika {programme} kwa udahili wa {intake}.\n\n"
               "Fungua kiungo chako ukubali nafasi hiyo na uchapishe barua yako ya udahili:\n{link}"),
    },
    "waitlisted": {
        "en": ("{university}: you are on the waiting list",
               "Dear {name},\n\nYour application {number} is on the waiting list for the {intake} intake. "
               "We will write again if a place becomes free.\n\n{link}"),
        "rw": ("{university}: uri ku rutonde rw'abategereje",
               "{name},\n\nDosiye yawe {number} iri ku rutonde rw'abategereje mu cyiciro cya {intake}. "
               "Tuzongera tukwandikire nihaboneka umwanya.\n\n{link}"),
        "fr": ("{university} : vous êtes sur liste d'attente",
               "Bonjour {name},\n\nVotre candidature {number} est sur liste d'attente pour la rentrée {intake}. "
               "Nous vous écrirons si une place se libère.\n\n{link}"),
        "sw": ("{university}: uko kwenye orodha ya kusubiri",
               "Habari {name},\n\nMaombi yako {number} yako kwenye orodha ya kusubiri kwa udahili wa {intake}. "
               "Tutakuandikia tena nafasi ikipatikana.\n\n{link}"),
    },
    "rejected": {
        "en": ("{university}: your application {number}",
               "Dear {name},\n\nThank you for applying. We are sorry: we cannot offer you a place in the {intake} intake.\n\n{link}"),
        "rw": ("{university}: dosiye yawe {number}",
               "{name},\n\nUrakoze gusaba. Tubabajwe no kukumenyesha ko tutabashije kuguha umwanya mu cyiciro cya {intake}.\n\n{link}"),
        "fr": ("{university} : votre candidature {number}",
               "Bonjour {name},\n\nMerci de votre candidature. Nous regrettons de ne pas pouvoir vous offrir de place "
               "pour la rentrée {intake}.\n\n{link}"),
        "sw": ("{university}: maombi yako {number}",
               "Habari {name},\n\nAsante kwa kutuma maombi. Samahani: hatuwezi kukupa nafasi katika udahili wa {intake}.\n\n{link}"),
    },
    "enrolled": {
        "en": ("{university}: welcome", "Dear {name},\n\nWelcome: you are now a student of {university} in {programme}. "
               "Your registration number is {reg_number}.\n\n{link}"),
        "rw": ("{university}: murakaza neza", "{name},\n\nMurakaza neza: ubu uri umunyeshuri wa {university} muri {programme}. "
               "Nimero yawe y'iyandikisha ni {reg_number}.\n\n{link}"),
        "fr": ("{university} : bienvenue", "Bonjour {name},\n\nBienvenue : vous êtes désormais étudiant(e) de {university} "
               "en {programme}. Votre matricule est {reg_number}.\n\n{link}"),
        "sw": ("{university}: karibu", "Habari {name},\n\nKaribu: sasa wewe ni mwanafunzi wa {university} katika {programme}. "
               "Namba yako ya usajili ni {reg_number}.\n\n{link}"),
    },
}


def tell(db: Session, a: Application, kind: str, **extra: str) -> bool:
    """Email the applicant about this step (once per application and step)."""
    b = db.get(Business, a.org_id)
    subject, body = MAIL[kind][a.locale if a.locale in LOCALES else "en"]
    programme = a.admitted_programme or a.first_choice
    values = {"university": b.name, "name": a.first_name, "number": a.number, "intake": a.intake.name,
              "programme": programme.name if programme else "", "link": notify.link(b.slug, f"/my-application/{a.token}"),
              "reg_number": "", **extra}
    key = f"{kind}:{a.id}" if kind in ("received", "enrolled") else f"{kind}:{a.id}:{a.decided_at.isoformat() if a.decided_at else ''}"
    return notify.queue(db, a.org_id, a.email, subject.format(**values), body.format(**values), kind, key)
