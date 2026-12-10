"""AC1: both fictional shapes are detected and recorded on the batch."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

from pathlib import Path

from sqlalchemy import func, select

from app.columns import detect_shape, canonicalize
from app.enums import BatchShape
from app.mapper import EventRecordMapper
from app.models import Event, EventAttendance, ImportBatch, ImportIssue

from conftest import FIXTURES, ORG_ID, SITE_ID
from helpers import write_csv

EVENT_CSV = FIXTURES / "event_level.csv"
ATTENDEE_CSV = FIXTURES / "attendee_level.csv"


def test_detect_shape_rules():
    assert detect_shape(["活动名称", "活动日期", "参与人姓名"])[0] is BatchShape.ATTENDEE_LEVEL
    assert detect_shape(["活动名称", "参与人手机号"])[0] is BatchShape.ATTENDEE_LEVEL
    assert detect_shape(["活动名称", "报名人数"])[0] is BatchShape.EVENT_LEVEL
    assert detect_shape(["活动名称", "备注"]) == (BatchShape.EVENT_LEVEL, True)


def test_canonicalize_aliases():
    mapping = canonicalize(
        ["主题", "活动日期", "时段", "活动类型", "形式", "场地", "主办方", "报名人数", "签到人数"]
    )
    assert mapping["title"] == 0
    assert mapping["event_date"] == 1
    assert mapping["time_text"] == 2
    assert mapping["venue"] == 5
    assert mapping["registered_count"] == 7


def test_acceptance_1_event_level_shape(session):
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(EVENT_CSV)
    session.commit()

    batch = session.get(ImportBatch, stats.batch_id)
    assert batch.shape == "event_level"
    assert batch.source_type == "event_record"
    assert stats.rows == 12
    assert stats.events == 12
    assert stats.attendance == 0
    assert session.scalar(select(func.count()).select_from(Event)) == 12
    assert session.scalar(select(func.count()).select_from(EventAttendance)) == 0


def test_acceptance_1_attendee_level_shape(session):
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(ATTENDEE_CSV)
    session.commit()

    batch = session.get(ImportBatch, stats.batch_id)
    assert batch.shape == "attendee_level"
    assert stats.rows == 36
    assert stats.events == 9
    assert stats.attendance == 27
    assert session.scalar(select(func.count()).select_from(Event)) == 9
    assert session.scalar(select(func.count()).select_from(EventAttendance)) == 27


def test_empty_attendee_column_still_means_attendee_level(session, tmp_path):
    path = write_csv(
        tmp_path / "empty-phone.csv",
        ["活动名称", "活动日期", "时间", "参与人姓名", "参与人企业", "参与人手机", "参与状态"],
        [["小型沙龙", "2026-07-01", "14:00-16:00", "吕青", "青禾设计", "", "已报名"]],
    )
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(path)
    session.commit()
    batch = session.get(ImportBatch, stats.batch_id)
    assert batch.shape == "attendee_level"


def test_no_shape_columns_falls_back_with_warning(session, tmp_path):
    path = write_csv(
        tmp_path / "bare.csv",
        ["活动名称", "活动日期", "时间", "备注"],
        [["内部复盘会", "2026-07-02", "10:00-11:00", ""]],
    )
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(path)
    session.commit()
    batch = session.get(ImportBatch, stats.batch_id)
    assert batch.shape == "event_level"
    codes = [
        issue.code
        for issue in session.scalars(
            select(ImportIssue).where(ImportIssue.batch_id == batch.id)
        )
    ]
    assert "SHAPE_ASSUMED" in codes
