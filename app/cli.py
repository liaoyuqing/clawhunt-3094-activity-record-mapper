"""Command line entry point: python -m app.cli import --file sheet.csv --org <uuid>."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid

from sqlalchemy.orm import Session

from .db import make_engine
from .mapper import EventRecordMapper
from .schema import create_tables


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("import", help="import one event-record sheet")
    run.add_argument("--file", required=True, help="CSV file to import")
    run.add_argument("--org", required=True, help="org UUID")
    run.add_argument("--site", default=None, help="site UUID")
    run.add_argument("--created-by", default=None, help="creator UUID")
    run.add_argument(
        "--create-tables",
        action="store_true",
        help="create the importer tables on the current search_path before running",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command != "import":
        return 2
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    engine = make_engine(dsn)
    if args.create_tables:
        create_tables(engine)
    with Session(engine) as session:
        mapper = EventRecordMapper(
            session,
            org_id=uuid.UUID(args.org),
            site_id=uuid.UUID(args.site) if args.site else None,
            created_by=uuid.UUID(args.created_by) if args.created_by else None,
        )
        stats = mapper.run_file(args.file)
        session.commit()
        print(json.dumps(stats.as_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
