"""Re-imports stay idempotent thanks to the natural keys."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

from sqlalchemy import func, select

from app.mapper import EventRecordMapper
from app.models import Contact, Event, EventAttendance

from conftest import FIXTURES, ORG_ID, SITE_ID

EVENT_CSV = FIXTURES / "event_level.csv"
ATTENDEE_CSV = FIXTURES / "attendee_level.csv"


def run(session, path):
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(path)
    session.commit()
    return stats


def test_event_level_reimport_is_idempotent(session):
    first = run(session, EVENT_CSV)
    second = run(session, EVENT_CSV)

    assert first.events_created == 12
    assert second.events_created == 0
    assert second.events_updated == 12
    assert session.scalar(select(func.count()).select_from(Event)) == 12


def test_attendee_level_reimport_is_idempotent(session):
    first = run(session, ATTENDEE_CSV)
    second = run(session, ATTENDEE_CSV)

    assert first.attendance_created == 27
    assert first.merged_rows == 9
    assert second.attendance_created == 0
    # 36 source rows all update their 27 existing records; nothing is re-created.
    assert second.attendance_updated == 36
    assert second.merged_rows == 0
    assert session.scalar(select(func.count()).select_from(EventAttendance)) == 27
    assert session.scalar(select(func.count()).select_from(Contact)) == 24
