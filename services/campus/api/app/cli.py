"""Command line for Nezal Campus.

    docker compose exec campus-api python -m app.cli seed-demo   # a demo university (local machine only)
"""

import argparse

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="a demo university: schools, programmes, modules, a year and students")
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        domain = get_settings().base_domain
        if domain != "localhost" and not domain.endswith(".localhost"):
            print("Refused: demo data is only for a local machine (CAMPUS_BASE_DOMAIN must be localhost).")
            return 1
        from . import demo

        for name, count in demo.seed():
            print(f"{name}: {count} students" if count else f"{name}: already set up, left as it is")
        print("Open http://campus.kigali-university.localhost")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
