"""Offline AC4 checks: status merge and count recalculation."""

from __future__ import annotations

import pytest

from app.enums import AttendanceStatus
from app.mapper import merge_status, recount


@pytest.mark.parametrize(
    ("current", "candidate", "expected"),
    [
        (AttendanceStatus.REGISTERED.value, AttendanceStatus.ATTENDED.value, "attended"),
        (AttendanceStatus.ATTENDED.value, AttendanceStatus.REGISTERED.value, "attended"),
        (AttendanceStatus.ABSENT.value, AttendanceStatus.REGISTERED.value, "registered"),
        (AttendanceStatus.REGISTERED.value, AttendanceStatus.ABSENT.value, "registered"),
        (AttendanceStatus.CANCELLED.value, AttendanceStatus.ABSENT.value, "absent"),
        (AttendanceStatus.ABSENT.value, AttendanceStatus.CANCELLED.value, "absent"),
        (AttendanceStatus.CANCELLED.value, AttendanceStatus.CANCELLED.value, "cancelled"),
    ],
)
def test_merge_status_precedence(current, candidate, expected):
    assert merge_status(current, candidate) == expected


def test_merge_is_order_independent_for_distinct_statuses():
    pairs = [
        ("attended", "registered"),
        ("attended", "absent"),
        ("attended", "cancelled"),
        ("registered", "absent"),
        ("registered", "cancelled"),
    ]
    for left, right in pairs:
        assert merge_status(left, right) == merge_status(right, left)


def test_recount_ignores_cancelled_and_counts_attended():
    assert recount(["attended", "registered", "absent", "cancelled"]) == (3, 1)
    assert recount([]) == (0, 0)
    assert recount(["cancelled", "cancelled"]) == (0, 0)


def test_recount_after_merge_keeps_one_attended():
    rows = ["registered", "attended", "cancelled"]
    merged = merge_status(rows[0], rows[1])
    assert merged == "attended"
    assert recount([merged, rows[2]]) == (1, 1)
