"""Command line for the HR server.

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
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (HR_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for company, added in demo.seed():
            print(f"{company}: {added} employees added" if added else f"{company}: already has employees, left as is")
        print("Open http://hr.<company>.localhost, e.g. http://hr.simba-market.localhost")
    return 0


if __name__ == "__main__":
    sys.exit(main())
