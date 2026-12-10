"""PostgreSQL 16 test harness: one throwaway schema per test session."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import make_engine
from app.demo import seed_reference
from app.schema import create_schema, create_tables, drop_schema, new_schema_name

ORG_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-000000003094")
SITE_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-00000000a094")
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "event_record"

_TABLES = (
    "import_issue, event_attendance, event, import_batch, member_roster_batch, contact"
)


@pytest.fixture(scope="session")
def engine():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        pytest.skip("DATABASE_URL is required to run the PostgreSQL 16 suite")
    schema = new_schema_name()
    admin = make_engine(dsn)
    create_schema(admin, schema)
    schema_engine = make_engine(dsn, schema=schema)
    try:
        create_tables(schema_engine)
        yield schema_engine
    finally:
        schema_engine.dispose()
        drop_schema(admin, schema)
        admin.dispose()


@pytest.fixture()
def session(engine):
    with Session(engine) as db:
        db.execute(text(f"TRUNCATE TABLE {_TABLES} RESTART IDENTITY CASCADE"))
        seed_reference(
            db,
            org_id=ORG_ID,
            site_id=SITE_ID,
            contacts_path=FIXTURES / "contacts.json",
        )
        db.commit()
        yield db
        db.rollback()
