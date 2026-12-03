"""Demo companies and people for trying Nezal on a local machine. Never for a real server.

    docker compose exec identity python -m app.cli seed-demo

Company ids are fixed (derived from the short name) so Nezal HR's own demo seeder can add the same
companies' employees without asking this service. Keep DEMO in step with services/hr/api/app/demo.py.
"""

import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import catalog
from .models import Application, Membership, Organization, SalaryScale, ScaleLevel, Subscription, User, utcnow
from .security import hash_password

DEMO_NAMESPACE = uuid.UUID("6f1c2b0e-3d55-4c7a-9a43-2f7d1e9b8c11")
EMAIL_DOMAIN = "demo.rw"
SUPER_ADMIN = ("superadmin@nezal.demo.rw", "Nezal Super Admin")

# Who people are: membership role and the applications they open (":manager" = manages that application).
ROLES = {
    "owner": ("owner", "", "Business owner"),
    "sysadmin": ("admin", "*", "System administrator"),
    "shop-manager": ("member", "pos:manager", "Shop manager"),
    "cashier": ("member", "pos", "Cashier"),
    "hr-manager": ("member", "hr:manager", "HR manager"),
    "employee": ("member", "hr", "Employee"),
    "registrar": ("member", "campus:manager", "Registrar"),
    "lecturer": ("member", "campus", "Lecturer"),
    "student": ("student", "campus", "Student"),  # a student's own account: Campus portal only, not billed
    "head": ("member", "campus", "Head of department"),
    "dean": ("member", "campus", "Dean"),
    "admissions": ("member", "campus", "Admissions officer"),  # named to the office in Campus itself
    "finance": ("member", "campus", "Finance officer"),
}

# slug, name, business type, applications, people (role key, full name)
DEMO = [
    ("kasha-pharmacy", "Kasha Pharmacy", "pharmacy", ("pos",),
     [("owner", "Aline Uwase"), ("shop-manager", "Jean Bosco Habimana"), ("sysadmin", "Eric Mugisha"),
      ("cashier", "Diane Mukamana")]),
    ("umuco-consulting", "Umuco Consulting", "other", ("hr",),
     [("owner", "Patrick Nkurunziza"), ("hr-manager", "Grace Uwimana"), ("employee", "Olivier Niyonzima"),
      ("sysadmin", "Claude Iradukunda")]),
    ("inzozi-restaurant", "Inzozi Restaurant", "restaurant", ("pos", "hr"),
     [("owner", "Josiane Ingabire"), ("shop-manager", "Fabrice Ndayisaba"), ("cashier", "Sandrine Umutoni"),
      ("hr-manager", "Yvonne Mukeshimana"), ("employee", "Emmanuel Hakizimana"), ("sysadmin", "Kevin Shema")]),
    ("simba-market", "Simba Market", "supermarket", ("pos", "hr"),
     [("owner", "Theogene Bizimana"), ("shop-manager", "Christine Uwera"), ("cashier", "David Manzi"),
      ("hr-manager", "Solange Nyiraneza"), ("employee", "Innocent Twagirimana"), ("sysadmin", "Alice Umuhoza")]),
    ("sawa-city", "Sawa City", "supermarket", ("pos", "hr", "servicedesk", "tasks", "projects", "finance"),
     [("owner", "Celestin Kayitare"), ("shop-manager", "Jeannette Uwamahoro"), ("cashier", "Fabrice Iradukunda"),
      ("hr-manager", "Esperance Mukandoli"), ("employee", "Gilbert Nsabimana"), ("sysadmin", "Yves Munyaneza")]),
    # Larger made-up organisations for Nezal HR (a digital services company and a mobile network operator).
    ("ikaze-digital", "Ikaze Digital Services", "other", ("hr",),
     [("owner", "Jean Claude Mugabo"), ("hr-manager", "Diane Uwase"), ("employee", "Josiane Mukamana"),
      ("sysadmin", "Eric Niyonsenga")]),
    ("imena-telecom", "Imena Telecom", "other", ("hr", "servicedesk", "tasks", "projects", "finance"),
     [("owner", "Alain Rwigema"), ("hr-manager", "Clementine Mukeshimana"), ("employee", "Aline Ingabire"),
      ("sysadmin", "Patrick Habimana")]),
    # A made-up private university for Nezal Campus.
    ("kigali-university", "Kigali University of Technology", "university", ("campus", "hr", "servicedesk"),
     [("owner", "Vestine Uwimana"), ("registrar", "Olivier Habimana"), ("lecturer", "Didier Nshimiyimana"),
      ("student", "Belyse Ingabire"), ("head", "Jeanne Mukamana"), ("dean", "Emmanuel Gasana"),
      ("admissions", "Chantal Uwamariya"), ("finance", "Jean de Dieu Nkusi"), ("hr-manager", "Ange Mutoni"), ("sysadmin", "Grace Umutesi")]),
    # Nezal's own company: its accountants keep Nezal's books (the subscriptions it bills) in Nezal Finance.
    ("nezal", "Nezal", "other", ("finance", "servicedesk", "hr"),
     [("owner", "Nadine Uwera"), ("hr-manager", "Eric Mugisha")]),
    ("ubumwe-shop", "Ubumwe Shop", "supermarket", ("pos",),
     [("owner", "Jeanne Mukandayisenga"), ("shop-manager", "Pacifique Mugabo"), ("sysadmin", "Samuel Rukundo")]),
]


def org_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, slug)


def email(role: str, slug: str) -> str:
    return f"{role}@{slug}.{EMAIL_DOMAIN}"


def _user(db: Session, address: str, name: str, password_hash: str) -> User:
    user = db.scalar(select(User).where(User.email == address))
    if user is None:
        user = User(email=address, full_name=name)
        db.add(user)
    user.full_name, user.password_hash, user.is_active = name, password_hash, True
    user.email_verified_at = user.email_verified_at or utcnow()
    user.failed_logins, user.locked_until = 0, None
    return user


def seed(db: Session, password: str | None = None) -> tuple[str, list[tuple[str, str, str, str]]]:
    """Create or refresh the demo; every demo account gets the same password. Returns it and the rows to print."""
    password = password or secrets.token_urlsafe(12)
    hashed = hash_password(password)
    catalog.ensure_catalog(db)
    for code in ("servicedesk", "campus", "tasks", "projects", "finance"):
        offered = db.get(Application, code)
        if offered is not None:
            offered.available = True  # offered on the demo platform (super admins decide on a real one)
    rows = []
    admin = _user(db, SUPER_ADMIN[0], SUPER_ADMIN[1], hashed)
    admin.is_platform_admin = True
    rows.append(("Nezal platform", "Super admin", SUPER_ADMIN[0], "admin console"))
    for slug, name, kind, apps, people in DEMO:
        org = db.get(Organization, org_id(slug)) or db.scalar(select(Organization).where(Organization.slug == slug))
        if org is None:
            org = Organization(id=org_id(slug), slug=slug)
            db.add(org)
        org.name, org.business_type, org.country, org.status, org.locked_at = name, kind, "RW", "active", None
        org.billing_due_at = None  # not billed
        db.flush()
        have = {s.application_code: s for s in db.scalars(select(Subscription).where(Subscription.organization_id == org.id))}
        for code in apps:
            sub = have.get(code) or Subscription(organization_id=org.id, application_code=code)
            sub.status, sub.ends_at = "active", None
            db.add(sub)
        for role_key, full_name in people:
            role, opens, label = ROLES[role_key]
            user = _user(db, email(role_key, slug), full_name, hashed)
            db.flush()
            member = db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.organization_id == org.id))
            if member is None:
                member = Membership(user_id=user.id, organization_id=org.id)
                db.add(member)
            member.role = role
            member.applications = ",".join(apps) if opens == "*" else opens
            rows.append((name, label, user.email, ", ".join(apps)))
    # The super admin also keeps Nezal's own books, and every company's profile is shared with its applications.
    platform = db.get(Organization, org_id("nezal"))
    if platform is not None and not db.scalar(select(Membership).where(Membership.user_id == admin.id,
                                                                     Membership.organization_id == platform.id)):
        db.add(Membership(user_id=admin.id, organization_id=platform.id, role="owner", applications=""))
    from .events import tell_company

    for slug, name, *_rest in DEMO:
        org = db.get(Organization, org_id(slug))
        org.tin = org.tin or str(100000000 + sum(map(ord, slug)) * 997 % 99999999)
        org.billing_address = org.billing_address or "Kigali, Rwanda"
        org.phone = org.phone or "+250 788 000 000"
        org.email = org.email or f"info@{slug}.{EMAIL_DOMAIN}"
        org.payment_details = org.payment_details or f"Bank of Kigali 00040-00{sum(map(ord, slug)) % 99999:05d} · MoMo Pay {sum(map(ord, slug)) % 900000 + 100000}"
        db.flush()
        tell_company(db, org)
    _demo_scale(db)
    db.commit()
    return password, rows


DEMO_SCALE = "Salary scale"
OLD_DEMO_SCALES = ("Demo scale (not official)",)
DEMO_LEVELS = [("1", 400), ("2", 560), ("3", 760), ("4", 1000), ("5", 1300), ("6", 1700)]


def _demo_scale(db: Session) -> None:
    """A made-up salary scale for trying positions; the real ones are typed in by a super admin. The name stays
    plain (it shows on HR's screens); the note in the admin console says the numbers are made up."""
    old = db.scalar(select(SalaryScale).where(SalaryScale.country == "RW", SalaryScale.name.in_(OLD_DEMO_SCALES)))
    if old is not None and not db.scalar(select(SalaryScale.id).where(SalaryScale.country == "RW", SalaryScale.name == DEMO_SCALE)):
        old.name = DEMO_SCALE  # seeded before under a name that confused people
        return
    if db.scalar(select(SalaryScale.id).where(SalaryScale.country == "RW", SalaryScale.name == DEMO_SCALE)):
        return
    scale = SalaryScale(country="RW", name=DEMO_SCALE, updated_by="demo seeder",
                        note="Demo: made-up numbers for local testing only. Replace them with the real scale.")
    scale.levels = [ScaleLevel(level=level, index=index, position=i) for i, (level, index) in enumerate(DEMO_LEVELS)]
    db.add(scale)
