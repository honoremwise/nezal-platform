"""Command line for the server.

Create (or promote) a Nezal super admin. Nobody exists yet to invite the first one, so this is
run once on the server:

    docker compose exec identity python -m app.cli make-admin you@example.com "Your Name"

It prints a one-time link (also emailed) to choose the password. No password is typed in the shell.

Run billing (invoices, overdue reminders, locking). The identity-billing service does this every hour;
--today pretends it is another day, to try the timeline locally:

    docker compose exec identity python -m app.cli run-billing
    docker compose exec identity python -m app.cli run-billing --today 2026-12-20

Demo companies and people for a local machine (refused unless the domain is localhost):

    docker compose exec identity python -m app.cli seed-demo
"""

import argparse
import sys
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from . import catalog, mailer
from .config import get_settings
from .db import SessionLocal
from .models import PasswordReset, User, utcnow
from .security import hash_password, hash_secret, new_token
from .services import audit


def make_admin(email: str, full_name: str) -> tuple[str, bool]:
    settings = get_settings()
    email = email.strip().lower()
    with SessionLocal() as db:
        catalog.ensure_catalog(db)
        user = db.scalar(select(User).where(User.email == email))
        created = user is None
        if user is None:
            # An unusable random password until the person chooses one through the link.
            user = User(email=email, full_name=full_name, password_hash=hash_password(new_token()))
            db.add(user)
        user.is_platform_admin = True
        db.flush()
        token = new_token()
        db.add(
            PasswordReset(user_id=user.id, token_hash=hash_secret(token), expires_at=utcnow() + timedelta(hours=24))
        )
        audit(db, None, "admin.make", email)
        db.commit()
    link = f"{settings.public_url}/reset-password?token={token}"
    mailer.send(email, "Your Nezal super admin account", f"Hello {full_name},\n\nChoose your password:\n{link}\n\nThe link works once within 24 hours.\n")
    return link, created


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("make-admin", help="create or promote a Nezal super admin")
    admin.add_argument("email")
    admin.add_argument("full_name")
    billing = commands.add_parser("run-billing", help="issue invoices, send reminders, lock unpaid companies")
    billing.add_argument("--today", type=date.fromisoformat, help="pretend it is this day (YYYY-MM-DD), at noon")
    commands.add_parser("push-keys", help="a new key pair for reminders on devices (Web Push)")
    commands.add_parser("calendar-reminders", help="email calendar reminders that are due (run every minute)")
    commands.add_parser("events", help="send this application's events and handle the ones it listens to (runs until stopped)")
    demo = commands.add_parser("seed-demo", help="demo companies and people, for a local machine only")
    demo.add_argument("--password", help="password for every demo account (default: a new random one)")
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        from . import demo as demo_data

        if get_settings().base_domain not in ("localhost", "nezal.localhost") and not get_settings().base_domain.endswith(".localhost"):
            print("Refused: demo accounts are only for a local machine (IDENTITY_BASE_DOMAIN must be localhost).")
            return 1
        if args.password is not None and len(args.password) < get_settings().min_password_length:
            print(f"Refused: the password needs at least {get_settings().min_password_length} characters.")
            return 1
        with SessionLocal() as db:
            password, rows = demo_data.seed(db, args.password)
        width = max(len(r[2]) for r in rows)
        print(f"Demo ready. Password for every account below: {password}")
        print("Sign in at " + get_settings().public_url + "/login (the sign-in code arrives in Mailpit).\n")
        current = None
        for company, label, address, apps in rows:
            if company != current:
                print(f"\n{company}  [{apps}]")
                current = company
            print(f"  {address.ljust(width)}  {label}")
        print("\nThen add the HR demo staff:  docker compose exec hr-api python -m app.cli seed-demo")
        return 0
    if args.command == "events":
        import logging

        from . import events

        logging.basicConfig(level=logging.INFO)
        events.run("identity.events")
        return 0
    if args.command == "push-keys":
        from . import push

        public, private = push.new_keys()
        print(f"NEZAL_PUSH_PUBLIC={public}\nNEZAL_PUSH_PRIVATE={private}")
        return 0
    if args.command == "calendar-reminders":
        from . import calendar as calendar_rules

        with SessionLocal() as db:
            sent = calendar_rules.send_reminders(db)
        if sent:
            print(f"Calendar reminders sent: {sent}")
        return 0
    if args.command == "run-billing":
        from . import billing as billing_rules

        now = None
        if args.today:
            now = datetime.combine(args.today, time(12, 0), tzinfo=billing_rules.end_of_day(args.today).tzinfo)
        with SessionLocal() as db:
            done = billing_rules.run_billing(db, now)
        print(f"Invoices issued: {done['issued']} · overdue reminders: {done['overdue']} · companies locked: {done['locked']}")
        return 0
    if args.command == "make-admin":
        link, created = make_admin(args.email, args.full_name)
        if created:
            print(f"No account used {args.email}, so a NEW account was created and made a super admin.")
            print(f"Choose its password here (valid 24 hours, once):\n{link}")
        else:
            print(f"{args.email} already had an account and is now a super admin. Its password is unchanged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
