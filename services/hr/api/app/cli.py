"""Command line for the HR server.

Daily email reminders (docker compose runs this every few hours; each reminder goes out once):

    docker compose exec hr-api python -m app.cli send-reminders

Erase former staff whose retention time is up (each company sets the years; also run every few hours):

    docker compose exec hr-api python -m app.cli retention

Demo employees for the demo companies (local machine only; run the account service's seed-demo first):

    docker compose exec hr-api python -m app.cli seed-demo
"""

import argparse
import sys

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="employees, contracts and departments for the demo companies")
    commands.add_parser("send-reminders", help="the daily email reminders, for every company (safe to run often)")
    commands.add_parser("retention", help="erase former staff whose retention time is up, for every company (safe to run often)")
    args = parser.parse_args(argv)
    from . import monitoring

    monitoring.start("hr-jobs", "HR_")
    if args.command == "send-reminders":
        from . import reminders

        sent = reminders.run()
        print(f"Reminders queued: {sum(sent.values())} for {len(sent)} companies")
        return 0
    if args.command == "retention":
        from .routes.privacy import run_retention

        done = run_retention()
        print(f"Former staff erased: {sum(done.values())} in {len(done)} companies")
        return 0
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (HR_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for company, added in demo.seed():
            print(f"{company}: {added} employees added" if added else f"{company}: already up to date")
        print("Open http://hr.<company>.localhost, e.g. http://hr.simba-market.localhost")
    return 0


if __name__ == "__main__":
    sys.exit(main())
