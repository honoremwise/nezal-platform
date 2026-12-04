"""Command line for the service desk.

    docker compose exec desk-api python -m app.cli seed-demo   # demo desks and tickets (local machine only)
    python -m app.cli worker                                    # deadlines, escalations and closing, every minute
"""

import argparse
import logging
import sys

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="desks, agents, articles and three weeks of tickets for the demo companies")
    worker = commands.add_parser("worker", help="check deadlines, escalate and close resolved tickets, forever")
    worker.add_argument("--once", action="store_true", help="run once and stop")
    commands.add_parser("events", help="send this application's events and handle the ones it listens to (runs until stopped)")
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (DESK_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for name, count in demo.seed():
            print(f"{name}: {count} tickets over {demo.DAYS} days" if count else f"{name}: already has tickets, left as it is")
        print("Open http://servicedesk.sawa-city.localhost or http://servicedesk.imena-telecom.localhost")
    elif args.command == "worker":
        logging.basicConfig(level=logging.INFO)
        from . import worker as w

        if args.once:
            print(f"{w.run_once()} emails queued")
        else:
            w.forever()
    if args.command == "events":
        from . import events

        logging.basicConfig(level=logging.INFO)
        events.run("desk.events")
    return 0


if __name__ == "__main__":
    sys.exit(main())
