"""Actions shared by the admin area, the public pages and the command line."""

import json
import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n, mailer
from .config import get_settings
from .models import AuditLog, Invitation, Organization, PriceTier, User, utcnow
from .security import hash_secret, new_token


def audit(db: Session, actor: User | None, action: str, target: str, **details) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            action=action,
            target=target[:120],
            details=json.dumps(details, default=str)[:2000] if details else None,
        )
    )


def invite(
    db: Session,
    organization: Organization,
    email: str,
    full_name: str,
    role: str,
    invited_by: User | None,
    locale: str = "en",
    applications: str = "",
) -> Invitation:
    """Create an invitation and email its link. Earlier open invitations for the same person are revoked."""
    settings = get_settings()
    now = utcnow()
    for old in db.scalars(
        select(Invitation).where(
            Invitation.organization_id == organization.id,
            Invitation.email == email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ):
        old.revoked_at = now
    token = new_token()
    invitation = Invitation(
        token_hash=hash_secret(token),
        organization_id=organization.id,
        email=email,
        full_name=full_name,
        role=role,
        applications=applications,
        invited_by_id=invited_by.id if invited_by else None,
        expires_at=now + timedelta(days=settings.invitation_days),
    )
    db.add(invitation)
    db.flush()
    t = i18n.translator(locale)
    mailer.send(
        email,
        t("email.invite.subject", org=organization.name),
        t(
            "email.invite.body",
            name=full_name,
            org=organization.name,
            role=t(f"role.{role}"),
            link=f"{settings.public_url}/invite?token={token}",
            days=settings.invitation_days,
        ),
    )
    return invitation


def find_invitation(db: Session, token: str) -> Invitation | None:
    if not token:
        return None
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == hash_secret(token)))
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= utcnow()
    ):
        return None
    return invitation


_NUMBER = re.compile(r"^\d{1,9}$")


def parse_tiers(model: str, rows: list[tuple[str, str, str]]) -> tuple[list[PriceTier], str | None]:
    """Turn form rows (min users, max users, amount) into price lines, or explain what is wrong.

    per_business: the first amount is the price for the whole business, any number of users.
    per_user_range: ranges must start at 1, follow each other without gaps, and only the last may be open.
    """
    filled = [(a.strip(), b.strip(), c.strip()) for a, b, c in rows if c.strip()]
    if not filled:
        return [], "Enter at least one price."
    if any(not _NUMBER.match(c) for _, _, c in filled):
        return [], "Prices are whole amounts without spaces or decimals."
    if model == "per_business":
        return [PriceTier(min_users=1, max_users=None, amount=int(filled[0][2]))], None

    tiers: list[PriceTier] = []
    expected_min = 1
    for index, (low, high, amount) in enumerate(filled):
        if not _NUMBER.match(low or ""):
            return [], "Every range needs a 'from' number of users."
        low_n = int(low)
        if low_n != expected_min:
            return [], f"Ranges must follow each other: this one should start at {expected_min} users."
        last = index == len(filled) - 1
        if high == "":
            if not last:
                return [], "Only the last range can be open-ended."
            high_n = None
        elif not _NUMBER.match(high) or int(high) < low_n:
            return [], "Each range must end at or after where it starts."
        else:
            high_n = int(high)
        tiers.append(PriceTier(min_users=low_n, max_users=high_n, amount=int(amount)))
        if high_n is not None:
            expected_min = high_n + 1
    return tiers, None
