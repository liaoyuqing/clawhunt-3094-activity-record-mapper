"""Failed-import rollback and failed-batch recording (needs a live database)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

from sqlalchemy import func, select

from app.mapper import EventRecordMapper, record_failed_import
from app.models import Event, EventAttendance, ImportBatch

from conftest import FIXTURES, ORG_ID, SITE_ID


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
