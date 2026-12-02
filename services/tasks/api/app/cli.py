"""Command line for Nezal Tasks.

    docker compose exec tasks-api python -m app.cli seed-demo   # demo boards, cards and OKRs (local machine only)
"""

import argparse
import sys

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="boards, six weeks of cards and their moves, and OKRs for the demo companies")
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (TASKS_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for name, count in demo.seed():
            print(f"{name}: {count} cards" if count else f"{name}: already has cards, left as it is")
        print("Open http://tasks.sawa-city.localhost or http://tasks.imena-telecom.localhost")
    return 0


if __name__ == "__main__":
    sys.exit(main())
