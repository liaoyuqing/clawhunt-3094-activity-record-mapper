"""The committed member-roster batch is a hard precondition."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, func, select

from app.mapper import EventRecordMapper, PreconditionError
from app.models import ImportBatch, MemberRosterBatch

from conftest import FIXTURES, ORG_ID, SITE_ID

EVENT_CSV = FIXTURES / "event_level.csv"


def test_missing_roster_blocks_import(session):
    session.execute(delete(MemberRosterBatch))
    session.commit()
    with pytest.raises(PreconditionError) as excinfo:
        EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(EVENT_CSV)
    assert "ROSTER_BATCH_MISSING" in str(excinfo.value)
    assert session.scalar(select(func.count()).select_from(ImportBatch)) == 0


def test_running_roster_batch_does_not_count(session):
    roster = session.scalars(select(MemberRosterBatch)).one()
    roster.status = "running"
    session.commit()
    with pytest.raises(PreconditionError):
        EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(EVENT_CSV)


def test_soft_deleted_roster_batch_does_not_count(session):
    roster = session.scalars(select(MemberRosterBatch)).one()
    roster.deleted_at = datetime.now(timezone.utc)
    session.commit()
    with pytest.raises(PreconditionError):
        EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(EVENT_CSV)
