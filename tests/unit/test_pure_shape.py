"""Offline AC1 checks for app/columns.py shape detection."""

from __future__ import annotations

from app.columns import detect_shape
from app.enums import BatchShape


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
