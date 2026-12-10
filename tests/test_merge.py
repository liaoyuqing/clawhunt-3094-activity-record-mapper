"""AC4: the same person twice in one event collapses into one row."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

import pytest
from sqlalchemy import func, select

from app.mapper import EventRecordMapper
from app.models import EventAttendance, ImportBatch

from conftest import ORG_ID, SITE_ID
from helpers import write_csv

HEADERS = ["活动名称", "活动日期", "时间", "活动类型", "参与人姓名", "参与人企业", "参与人手机", "参与状态"]


def run(session, tmp_path, rows):
    path = write_csv(tmp_path / "merge.csv", HEADERS, rows)
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(path)
    session.commit()
    return stats


def test_registered_then_attended_keeps_attended(session, tmp_path):
    stats = run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-09-01", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已报名"],
            ["会员沙龙", "2026-09-01", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "138 0000 1001", "已签到"],
        ],
    )
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.status == "attended"
    assert attendance.merged_count == 2
    assert stats.merged_rows == 1
    assert session.get(ImportBatch, stats.batch_id).merged_rows == 1


def test_attended_then_registered_keeps_attended(session, tmp_path):
    run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-09-02", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已签到"],
            ["会员沙龙", "2026-09-02", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已报名"],
        ],
    )
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.status == "attended"


def test_cancelled_never_beats_later_status(session, tmp_path):
    run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-09-03", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "取消"],
            ["会员沙龙", "2026-09-03", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已签到"],
            ["会员沙龙", "2026-09-03", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已报名"],
        ],
    )
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.status == "attended"
    assert attendance.merged_count == 3


def test_absent_and_registered_take_registered(session, tmp_path):
    run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-09-04", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "缺席"],
            ["会员沙龙", "2026-09-04", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已报名"],
        ],
    )
    assert session.scalars(select(EventAttendance)).one().status == "registered"


def test_same_person_in_two_events_stays_two_rows(session, tmp_path):
    run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-09-05", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已签到"],
            ["会员沙龙", "2026-09-06", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", "已报名"],
        ],
    )
    assert session.scalar(select(func.count()).select_from(EventAttendance)) == 2


def test_two_guests_with_same_label_merge(session, tmp_path):
    stats = run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-09-07", "14:00-16:00", "沙龙", "陈默", "", "", "已报名"],
            ["会员沙龙", "2026-09-07", "14:00-16:00", "沙龙", "陈默", "", "", "已签到"],
        ],
    )
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.guest_name == "陈默"
    assert attendance.contact_id is None
    assert attendance.status == "attended"
    assert stats.merged_rows == 1


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("取消", "缺席", "absent"),
        ("缺席", "已报名", "registered"),
        ("已报名", "已签到", "attended"),
        ("取消", "取消", "cancelled"),
    ],
)
def test_status_priority_matrix(session, tmp_path, first, second, expected):
    run(
        session,
        tmp_path,
        [
            ["会员沙龙", "2026-09-08", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", first],
            ["会员沙龙", "2026-09-08", "14:00-16:00", "沙龙", "林知夏", "星澜科技", "13800001001", second],
        ],
    )
    assert session.scalars(select(EventAttendance)).one().status == expected
