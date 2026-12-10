"""Event-level rules: natural key, all-day, counts and bad rows."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.mapper import EventRecordMapper
from app.models import Event, ImportBatch, ImportIssue

from conftest import ORG_ID, SITE_ID
from helpers import write_csv

HEADERS = ["主题", "活动日期", "时间", "活动类型", "形式", "地点", "主办方类型", "报名人数", "签到人数"]
SHANGHAI = ZoneInfo("Asia/Shanghai")


def run(session, tmp_path, rows):
    path = write_csv(tmp_path / "events.csv", HEADERS, rows)
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(path)
    session.commit()
    return stats


def test_traditional_and_punctuation_share_one_natural_key(session, tmp_path):
    stats = run(
        session,
        tmp_path,
        [
            ["会员专属沙龙：AI 与产业升级", "2026-08-01", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "20", "18"],
            ["會員專屬沙龍 AI 與產業升級", "2026-08-01", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "22", "19"],
        ],
    )
    events = session.scalars(select(Event)).all()
    assert len(events) == 1
    assert stats.events == 1
    assert stats.events_created == 1
    assert stats.events_updated == 1
    assert events[0].registered_count == 22
    assert events[0].attended_count == 19


def test_different_start_time_is_a_different_event(session, tmp_path):
    run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-08-02", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "20", "18"],
            ["会员沙龙", "2026-08-02", "15:00-17:00", "沙龙", "线下", "3F", "空间自办", "20", "18"],
        ],
    )
    assert session.scalar(select(func.count()).select_from(Event)) == 2


def test_all_day_event(session, tmp_path):
    run(
        session,
        tmp_path,
        [["会员开放日", "2026-08-03", "全天", "参访", "线下", "1F", "空间自办", "60", "54"]],
    )
    event = session.scalars(select(Event)).one()
    assert event.all_day is True
    starts = event.starts_at.astimezone(SHANGHAI).strftime("%H:%M")
    ends = event.ends_at.astimezone(SHANGHAI).strftime("%H:%M")
    assert (starts, ends) == ("09:00", "18:00")


def test_missing_title_skips_only_that_row(session, tmp_path):
    stats = run(
        session,
        tmp_path,
        [
            ["", "2026-08-04", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "10", "8"],
            ["会员沙龙", "2026-08-04", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "10", "8"],
        ],
    )
    assert stats.events == 1
    assert stats.errors == 1
    batch = session.get(ImportBatch, stats.batch_id)
    codes = [issue.code for issue in batch.issues]
    assert "REQUIRED_FIELD_MISSING" in codes


def test_invalid_date_is_reported(session, tmp_path):
    stats = run(
        session,
        tmp_path,
        [["会员沙龙", "2026-02-30", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "10", "8"]],
    )
    assert stats.events == 0
    batch = session.get(ImportBatch, stats.batch_id)
    assert [issue.code for issue in batch.issues] == ["DATE_INVALID"]


def test_invalid_time_range_is_reported(session, tmp_path):
    stats = run(
        session,
        tmp_path,
        [["会员沙龙", "2026-08-05", "16:00-14:00", "沙龙", "线下", "3F", "空间自办", "10", "8"]],
    )
    assert stats.events == 0
    batch = session.get(ImportBatch, stats.batch_id)
    assert "TIME_RANGE_INVALID" in [issue.code for issue in batch.issues]


def test_bad_count_is_null_with_warning(session, tmp_path):
    run(
        session,
        tmp_path,
        [["会员沙龙", "2026-08-06", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "三十", "8"]],
    )
    event = session.scalars(select(Event)).one()
    assert event.registered_count is None
    assert event.attended_count == 8


def test_unknown_enum_becomes_other(session, tmp_path):
    run(
        session,
        tmp_path,
        [["季度大会", "2026-08-07", "14:00-16:00", "论坛", "线下", "1F", "空间自办", "100", "90"]],
    )
    event = session.scalars(select(Event)).one()
    assert event.event_type == "other"
    batch = session.scalars(select(ImportBatch)).one()
    codes = [issue.code for issue in batch.issues]
    assert "ENUM_UNKNOWN" in codes


def test_attended_greater_than_registered_is_a_warning(session, tmp_path):
    run(
        session,
        tmp_path,
        [["投融资对接会", "2026-08-08", "16:00-18:00", "路演", "线下", "3F", "合作方主办", "35", "36"]],
    )
    batch = session.scalars(select(ImportBatch)).one()
    mismatch = session.scalars(
        select(ImportIssue).where(
            ImportIssue.batch_id == batch.id, ImportIssue.code == "COUNT_MISMATCH"
        )
    ).all()
    assert len(mismatch) == 1
    assert mismatch[0].row_number == 2


def test_reimport_updates_title_but_keeps_one_event(session, tmp_path):
    run(
        session,
        tmp_path,
        [["会员专属沙龙：AI 与产业升级", "2026-08-09", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "20", "18"]],
    )
    run(
        session,
        tmp_path,
        [["会员专属沙龙 AI 与产业升级", "2026-08-09", "14:00-16:00", "沙龙", "线下", "3F", "空间自办", "20", "18"]],
    )
    events = session.scalars(select(Event)).all()
    assert len(events) == 1
    assert events[0].title == "会员专属沙龙 AI 与产业升级"
