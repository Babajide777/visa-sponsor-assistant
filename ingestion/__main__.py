"""Command line: `python -m ingestion update` or `python -m ingestion rollback`."""

import argparse
import logging
import sys
from collections.abc import Sequence

from sqlalchemy import Engine

from app.core.config import get_settings
from app.db.engine import make_engine
from ingestion.errors import UpdateError
from ingestion.govuk import GovUkClient
from ingestion.update import Outcome, roll_back, update_register

_MESSAGES = {
    "unchanged": "Already up to date.",
    "busy": "Another update is running, so this one stopped.",
    "trial": "Trial run, nothing saved: {added:,} would be added and {removed:,} removed, "
    "leaving {total:,}.",
    "updated": "Done: {added:,} added and {removed:,} removed, leaving {total:,}.",
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ingestion", description="Sponsor register updates.")
    commands = parser.add_subparsers(dest="command", required=True)
    update = commands.add_parser("update", help="load the newest register from GOV.UK")
    update.add_argument("--dry-run", action="store_true", help="show the changes, save nothing")
    update.add_argument(
        "--accept", type=int, metavar="VERSION", help="use a rejected version you have checked"
    )
    commands.add_parser("rollback", help="go back to the version before the live one")
    return parser


def _run(arguments: argparse.Namespace, engine: Engine, client: GovUkClient) -> Outcome:
    if arguments.command == "rollback":
        return roll_back(engine)
    return update_register(engine, client, dry_run=arguments.dry_run, accept=arguments.accept)


def main(argv: Sequence[str] | None = None, client: GovUkClient | None = None) -> int:
    """Returns the exit code: 1 means a person needs to look, which fails the scheduled job."""
    arguments = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    engine = make_engine(get_settings())
    try:
        outcome = _run(arguments, engine, client or GovUkClient())
    except UpdateError as error:
        print(f"Not updated: {error}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(_MESSAGES[outcome.result].format(**vars(outcome)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
