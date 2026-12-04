"""Command line for Nezal Projects.

    docker compose exec projects-api python -m app.cli seed-demo   # demo teams, projects, tasks, portfolios and goals (local machine only)
    python -m app.cli worker                                     # deadline reminders, every few minutes
"""

import argparse
import sys

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="teams, projects, tasks, portfolios and goals for the demo companies")
    commands.add_parser("events", help="send this application's events and handle the ones it listens to (runs until stopped)")
    worker = commands.add_parser("worker", help="remind people of tasks due soon or late, forever")
    worker.add_argument("--once", action="store_true", help="run once and stop")
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (PROJECTS_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for name, count in demo.seed():
            print(f"{name}: {count} tasks" if count else f"{name}: already has tasks, left as it is")
        print("Open http://projects.sawa-city.localhost or http://projects.imena-telecom.localhost")
    elif args.command == "worker":
        import logging

        from . import worker as w

        logging.basicConfig(level=logging.INFO)
        if args.once:
            print(f"{w.run_once()} reminders sent")
        else:
            w.forever()
    elif args.command == "events":
        import logging

        from . import events

        logging.basicConfig(level=logging.INFO)
        events.run("projects.events")
    return 0


if __name__ == "__main__":
    sys.exit(main())
