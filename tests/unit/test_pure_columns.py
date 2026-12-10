"""Offline checks for app/columns.py: aliases and shape detection."""

from __future__ import annotations

from app.columns import canonicalize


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


def test_unknown_headers_are_ignored():
    assert canonicalize(["随便一列", "活动名称"]) == {"title": 1}
