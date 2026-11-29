"""Command line for the POS server.

Demo supermarkets with three weeks of trading (local machine only; run the account service's seed-demo first):

    docker compose exec pos-api python -m app.cli seed-demo
"""

import argparse
import sys

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="catalogue, stock, customers and three weeks of sales for the demo supermarkets")
    commands.add_parser("events", help="send this application's events and handle the ones it listens to (runs until stopped)")
    args = parser.parse_args(argv)
    if args.command == "events":
        import logging

        from . import events

        logging.basicConfig(level=logging.INFO)
        events.run("pos.events")
        return 0
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (POS_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for shop, sales in demo.seed():
            print(f"{shop}: {sales} sales over {demo.DAYS} days" if sales else f"{shop}: already has sales, left as it is")
        print("Open http://pos.simba-market.localhost or http://pos.sawa-city.localhost")
    return 0


if __name__ == "__main__":
    sys.exit(main())
