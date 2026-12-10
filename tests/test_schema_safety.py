"""Schema lifecycle guard and failed-import rollback (needs DATABASE_URL)."""

from __future__ import annotations

import os
import uuid

import pytest

pytestmark = pytest.mark.db

from sqlalchemy import func, select, text

from app.db import make_engine
from app.mapper import EventRecordMapper, record_failed_import
from app.models import Event, EventAttendance, ImportBatch
from app.schema import (
    SchemaSafetyError,
    create_schema,
    create_tables,
    drop_schema,
    external_dependents,
    new_schema_name,
    schema_owner,
)

from conftest import FIXTURES, ORG_ID, SITE_ID


def test_unowned_schema_is_never_dropped(engine):
    with pytest.raises(SchemaSafetyError):
        drop_schema(engine, new_schema_name())


def test_invalid_name_is_rejected_before_sql(engine):
    with pytest.raises(SchemaSafetyError):
        drop_schema(engine, "public")


def test_created_schema_can_be_dropped_and_disappears(engine):
    name = new_schema_name()
    create_schema(engine, name)
    assert schema_owner(engine, name) is not None
    drop_schema(engine, name)
    assert schema_owner(engine, name) is None


def _relation_count(engine, schema):
    with engine.connect() as connection:
        return connection.scalar(
            text(
                "SELECT count(*) FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = :schema"
            ),
            {"schema": schema},
        )


def test_drop_removes_all_relations_without_cascade(engine):
    dsn = os.environ["DATABASE_URL"]
    name = new_schema_name()
    create_schema(engine, name)
    schema_engine = make_engine(dsn, schema=name)
    try:
        create_tables(schema_engine)
        assert _relation_count(engine, name) > 0
        drop_schema(engine, name)
        assert schema_owner(engine, name) is None
        assert _relation_count(engine, name) == 0
    finally:
        schema_engine.dispose()
        if schema_owner(engine, name) is not None:
            drop_schema(engine, name)


def test_drop_refused_when_external_schema_depends_on_it(engine):
    with engine.connect() as connection:
        target = connection.scalar(text("SELECT current_schema()"))
    probe = "probe3094_" + uuid.uuid4().hex[:8]
    admin = make_engine(os.environ["DATABASE_URL"])
    try:
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{probe}"'))
            connection.execute(
                text(
                    f'CREATE TABLE "{probe}".probe_fk ('
                    "id integer PRIMARY KEY, "
                    f"event_id uuid REFERENCES \"{target}\".event(id))"
                )
            )
        deps = external_dependents(engine, target)
        assert any(
            d.dependent_schema == probe
            and d.dependent_relation == "probe_fk"
            and d.referenced_relation == "event"
            for d in deps
        )
        with pytest.raises(SchemaSafetyError, match="external dependents"):
            drop_schema(engine, target)
        assert schema_owner(engine, target) is not None
    finally:
        with admin.begin() as connection:
            connection.execute(text(f'DROP TABLE IF EXISTS "{probe}".probe_fk'))
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{probe}"'))
        admin.dispose()
    assert external_dependents(engine, target) == []


def test_custom_prefix_can_create_and_drop(engine, monkeypatch):
    import re

    import app.schema as schema_module

    monkeypatch.setattr(schema_module, "SCHEMA_PREFIX", "probe3094_")
    monkeypatch.setattr(
        schema_module, "SCHEMA_RE", re.compile(r"^probe3094_[0-9a-f]{8}$")
    )
    name = schema_module.new_schema_name()
    assert name.startswith("probe3094_")
    schema_module.create_schema(engine, name)
    try:
        assert schema_module.schema_owner(engine, name) is not None
    finally:
        schema_module.drop_schema(engine, name)
    assert schema_module.schema_owner(engine, name) is None
    with pytest.raises(SchemaSafetyError):
        schema_module.validate_schema_name("import3094_deadbeef")


def test_failed_import_rolls_back_all_rows_and_records_error(session, monkeypatch):
    mapper = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID)

    def explode(*args, **kwargs):
        raise RuntimeError("simulated import failure")

    monkeypatch.setattr(mapper, "_import_event_level", explode)
    with pytest.raises(RuntimeError):
        mapper.run_file(FIXTURES / "event_level.csv")

    session.rollback()
    assert session.scalar(select(func.count()).select_from(Event)) == 0
    assert session.scalar(select(func.count()).select_from(EventAttendance)) == 0
    assert session.scalar(select(func.count()).select_from(ImportBatch)) == 0

    batch = record_failed_import(
        session,
        org_id=ORG_ID,
        site_id=SITE_ID,
        file_name="event_level.csv",
        headers=["活动名称", "活动日期", "时间"],
        error=RuntimeError("simulated import failure"),
    )
    session.commit()
    stored = session.get(ImportBatch, batch.id)
    assert stored is not None
    assert stored.status == "failed"
    assert "simulated import failure" in (stored.error_message or "")
