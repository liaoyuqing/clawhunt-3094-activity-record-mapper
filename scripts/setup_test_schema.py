"""Create a long-lived test schema and its tables.

Usage::

    python scripts/setup_test_schema.py --schema import3094_verify --create-only

The tool is intentionally idempotent and has no destructive action.  Removing a
schema is a DBA task performed outside this repository.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import make_engine  # noqa: E402
from app.models import Base  # noqa: E402
from app.schema import create_schema, create_tables, validate_schema_name  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", default=os.environ.get("MAPPER_TEST_SCHEMA"))
    parser.add_argument(
        "--create-only",
        action="store_true",
        help="required: this tool only creates, it never deletes",
    )
    args = parser.parse_args()

    if not args.create_only:
        parser.error("--create-only is required; this tool has no destructive action")
    if not args.schema:
        parser.error("--schema or MAPPER_TEST_SCHEMA is required")
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        parser.error("DATABASE_URL is required")

    schema = validate_schema_name(args.schema)
    admin = make_engine(dsn)
    try:
        with admin.connect() as connection:
            existed = connection.scalar(
                text("SELECT count(*) FROM pg_namespace WHERE nspname = :name"),
                {"name": schema},
            )
        create_schema(admin, schema)
        engine = make_engine(dsn, schema=schema)
        try:
            create_tables(engine)
        finally:
            engine.dispose()
        print(
            f"schema={schema} present={bool(existed)} "
            f"tables={len(Base.metadata.sorted_tables)} mode=create-only"
        )
    finally:
        admin.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
