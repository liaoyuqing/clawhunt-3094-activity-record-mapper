"""Offline checks for pure mapper helpers: status, counts, guest keys."""

from __future__ import annotations

import uuid

import pytest

from app.mapper import (
    contact_person_key,
    count_mismatch,
    guest_person_key,
    highest_status,
    recompute_counts,
)
from app.enums import AttendanceStatus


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
def test_highest_status(current, candidate, expected):
    assert highest_status(current, candidate) == expected


def test_recompute_counts_ignores_cancelled():
    statuses = ["attended", "registered", "absent", "cancelled"]
    assert recompute_counts(statuses) == (3, 1)


def test_recompute_counts_on_empty_and_cancelled_only():
    assert recompute_counts([]) == (0, 0)
    assert recompute_counts(["cancelled", "cancelled"]) == (0, 0)


def test_recompute_counts_all_attended():
    assert recompute_counts(["attended", "attended"]) == (2, 2)


def test_count_mismatch_only_when_declared():
    assert count_mismatch(None, 3) is False
    assert count_mismatch(3, 3) is False
    assert count_mismatch(4, 3) is True
    assert count_mismatch(2, 3) is True


def test_guest_person_key_normalises_company_suffix():
    assert guest_person_key("邵岚", "云杉数据有限公司", None) == guest_person_key(
        " 邵 岚 ", "云杉数据", ""
    )


def test_guest_person_key_falls_back_to_phone():
    assert guest_person_key("", "", "13800138000") == "g:13800138000|"


def test_contact_person_key():
    contact_id = uuid.UUID("6f1d6f0e-0000-4000-8000-000000003094")
    assert contact_person_key(contact_id) == f"c:{contact_id}"
