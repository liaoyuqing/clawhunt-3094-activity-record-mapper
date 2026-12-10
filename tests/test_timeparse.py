"""AC2: at least six time spellings, plus the edges around them."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

import pytest

from app.timeparse import TimeParseError, parse_time_window

CASES = [
    ("14:00-16:00", "14:00", "16:00", False),
    ("14：00～16：00", "14:00", "16:00", False),
    ("下午2点到4点", "14:00", "16:00", False),
    ("全天", "09:00", "18:00", True),
    ("9:30~11:00", "09:30", "11:00", False),
    ("晚上7点到9点", "19:00", "21:00", False),
    ("上午9点-11点半", "09:00", "11:30", False),
    ("下午两点到四点", "14:00", "16:00", False),
    ("14:00 至 16:00", "14:00", "16:00", False),
    ("9点30分到11点", "09:30", "11:00", False),
    ("中午12点到13点", "12:00", "13:00", False),
    ("上午12点到下午1点", "00:00", "13:00", False),
    ("全天 14:00-16:00", "14:00", "16:00", False),
]


@pytest.mark.parametrize(("raw", "want_start", "want_end", "want_all_day"), CASES)
def test_time_window(raw, want_start, want_end, want_all_day):
    window = parse_time_window(raw)
    assert window.starts.strftime("%H:%M") == want_start
    assert window.ends.strftime("%H:%M") == want_end
    assert window.all_day is want_all_day
    assert window.ends > window.starts


def test_explicit_range_wins_over_all_day_marker():
    window = parse_time_window("全天 14:00-16:00")
    assert (window.starts.strftime("%H:%M"), window.ends.strftime("%H:%M")) == ("14:00", "16:00")
    assert window.all_day is False


def test_single_time_is_marked_inferred():
    window = parse_time_window("14:00")
    assert window.starts.strftime("%H:%M") == "14:00"
    assert window.ends.strftime("%H:%M") == "16:00"
    assert window.inferred_end is True


@pytest.mark.parametrize("raw", ["24:00", "16:00-14:00", "14:00-14:00", "", "上午", "下午2点到"])
def test_invalid_time_is_rejected(raw):
    with pytest.raises(TimeParseError):
        parse_time_window(raw)


def test_pm_prefix_inherits_to_end_when_absent():
    assert parse_time_window("下午2点到4点").ends.strftime("%H:%M") == "16:00"
    assert parse_time_window("晚上7点到9点").ends.strftime("%H:%M") == "21:00"


def test_end_prefix_inheritance_three_cases():
    cases = [
        ("下午2点到4点", "14:00", "16:00"),
        ("晚上7点到9点半", "19:00", "21:30"),
        ("上午9点-11点半", "09:00", "11:30"),
    ]
    for raw, want_start, want_end in cases:
        window = parse_time_window(raw)
        assert (window.starts.strftime("%H:%M"), window.ends.strftime("%H:%M")) == (
            want_start,
            want_end,
        )
