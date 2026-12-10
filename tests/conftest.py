"""PostgreSQL 16 test harness over a caller-provided, long-lived schema.

The suite never creates or removes a schema on its own beyond
CREATE SCHEMA IF NOT EXISTS; schema provisioning and deletion belong to the
DBA.  Tables are created through Alembic, and per-test cleanup uses DELETE only.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import make_engine
from app.demo import seed_reference
from app.models import Base
from app.schema import create_schema, validate_schema_name

ORG_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-000000003094")
SITE_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-00000000a094")
ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "event_record"

_USAGE = (
    "database tests need DATABASE_URL and MAPPER_TEST_SCHEMA; "
    "run: python scripts/setup_test_schema.py --schema import3094_verify --create-only"
)


def _clear(session: Session) -> None:
    """Delete rows in reverse dependency order; no DDL involved."""

    for table in reversed(Base.metadata.sorted_tables):
        session.execute(delete(table))
    session.commit()


@pytest.fixture(scope="session")
def engine():
    dsn = os.environ.get("DATABASE_URL")
    schema = os.environ.get("MAPPER_TEST_SCHEMA")
    if not dsn or not schema:
        pytest.skip(_USAGE)
    validate_schema_name(schema)
    admin = make_engine(dsn)
    create_schema(admin, schema)
    alembic_cfg = Config(str(ROOT / "alembic.ini"))
    command.upgrade(alembic_cfg, "head")
    schema_engine = make_engine(dsn, schema=schema)
    try:
        yield schema_engine
    finally:
        schema_engine.dispose()
        admin.dispose()


@pytest.fixture()
def session(engine):
    with Session(engine) as db:
        _clear(db)
        seed_reference(
            db,
            org_id=ORG_ID,
            site_id=SITE_ID,
            contacts_path=FIXTURES / "contacts.json",
        )
        db.commit()
        yield db
        db.rollback()
        _clear(db)
