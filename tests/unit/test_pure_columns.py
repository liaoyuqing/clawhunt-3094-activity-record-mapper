"""Offline checks for app/columns.py: aliases and shape detection."""

from __future__ import annotations

from app.columns import canonicalize, detect_shape
from app.enums import BatchShape


def test_aliases_and_parenthetical_suffixes():
    mapping = canonicalize(
        ["主题（必填）", "活动日期", "开始时间", "结束时间", "报名人数（人）", "签到人数（人）"]
    )
    assert mapping["title"] == 0
    assert mapping["event_date"] == 1
    assert mapping["start_time"] == 2
    assert mapping["end_time"] == 3
    assert mapping["registered_count"] == 4
    assert mapping["attended_count"] == 5


def test_attendee_columns_win_over_counts():
    assert detect_shape(["活动名称", "报名人数", "参与人姓名"])[0] is BatchShape.ATTENDEE_LEVEL
    assert detect_shape(["活动名称", "签到人数", "参与人手机号"])[0] is BatchShape.ATTENDEE_LEVEL


def test_count_columns_mean_event_level():
    shape, assumed = detect_shape(["活动名称", "活动日期", "报名人数"])
    assert shape is BatchShape.EVENT_LEVEL
    assert assumed is False


def test_missing_shape_columns_fall_back_with_flag():
    shape, assumed = detect_shape(["活动名称", "备注"])
    assert shape is BatchShape.EVENT_LEVEL
    assert assumed is True


def test_unknown_headers_are_ignored():
    assert canonicalize(["随便一列", "活动名称"]) == {"title": 1}
