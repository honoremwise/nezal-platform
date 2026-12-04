"""Command line for Nezal Finance.

    docker compose exec finance-api python -m app.cli seed-demo   # demo books (local machine only)
"""

import argparse
import sys

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="demo books for the demo companies")
    commands.add_parser("events", help="send this application's events and handle the ones it listens to (runs until stopped)")
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (FINANCE_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for name, count in demo.seed():
            print(f"{name}: {count} invoices and bills" if count else f"{name}: already has books, left as it is")
        print("Open http://finance.sawa-city.localhost or http://finance.imena-telecom.localhost")
    if args.command == "events":
        import logging

        from . import events

        logging.basicConfig(level=logging.INFO)
        events.run("finance.events")
    return 0


if __name__ == "__main__":
    sys.exit(main())
