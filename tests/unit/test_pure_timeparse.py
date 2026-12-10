"""Offline checks for app/timeparse.py: no database, no DATABASE_URL."""

from __future__ import annotations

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
    ("09:00至18:00", "09:00", "18:00", False),
    ("14:00—16:00", "14:00", "16:00", False),
]


@pytest.mark.parametrize(("raw", "starts", "ends", "all_day"), CASES)
def test_time_spellings(raw, starts, ends, all_day):
    window = parse_time_window(raw)
    assert window.starts.strftime("%H:%M") == starts
    assert window.ends.strftime("%H:%M") == ends
    assert window.all_day is all_day
    assert window.inferred_end is False


def test_end_prefix_inherits_from_the_start_prefix():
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


def test_single_start_infers_two_hours():
    window = parse_time_window("14:00")
    assert window.starts.strftime("%H:%M") == "14:00"
    assert window.ends.strftime("%H:%M") == "16:00"
    assert window.inferred_end is True


@pytest.mark.parametrize("raw", ["24:00-25:00", "16:00-14:00", "25:00", ""])
def test_invalid_windows_raise(raw):
    with pytest.raises(TimeParseError):
        parse_time_window(raw)


def test_explicit_window_after_all_day_marker_is_not_all_day():
    window = parse_time_window("全天 14:00-16:00")
    assert window.starts.strftime("%H:%M") == "14:00"
    assert window.ends.strftime("%H:%M") == "16:00"
    assert window.all_day is False
