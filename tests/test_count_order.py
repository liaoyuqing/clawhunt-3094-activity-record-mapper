"""Count reconciliation across shapes: both import orders converge on detail counts."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

from sqlalchemy import delete, func, select

from app.mapper import EventRecordMapper
from app.models import Event, EventAttendance, ImportBatch, ImportIssue

from conftest import ORG_ID, SITE_ID
from helpers import write_csv

TITLE = "国际论坛：国发经济与产业升级"
DAY = "2026-10-20"
TIME = "14:00-16:00"

EVENT_HEADERS = ["主题", "活动日期", "时间", "活动类型", "形式", "地点", "主办方类型", "报名人数", "签到人数"]
ATTENDEE_HEADERS = [
    "活动名称",
    "活动日期",
    "时间",
    "活动类型",
    "形式",
    "地点",
    "主办方类型",
    "报名人数",
    "签到人数",
    "参与人姓名",
    "参与人企业",
    "参与人手机",
    "参与状态",
]


def event_rows(registered: str, attended: str) -> list[list[str]]:
    return [[TITLE, DAY, TIME, "沙龙", "线下", "3F", "空间自办", registered, attended]]


def attendee_rows(registered: str, attended: str) -> list[list[str]]:
    """Four detail rows: 2 attended, 1 registered, 1 cancelled => detail counts 3/2."""

    meta = [TITLE, DAY, TIME, "沙龙", "线下", "3F", "空间自办", registered, attended]
    return [
        meta + ["林知夏", "星澜科技", "13800001001", "已签到"],
        meta + ["周砚", "云脊智能", "13800001002", "已签到"],
        meta + ["蒲月", "青禾设计", "", "已报名"],
        meta + ["沈禾", "蓝湾资本", "13800001003", "取消"],
    ]


def run_csv(session, tmp_path, name, headers, rows):
    path = write_csv(tmp_path / name, headers, rows)
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(path)
    session.commit()
    return stats


def count_mismatches(session, stats):
    return session.scalars(
        select(ImportIssue)
        .where(
            ImportIssue.batch_id == stats.batch_id,
            ImportIssue.code == "COUNT_MISMATCH",
        )
        .order_by(ImportIssue.field)
    ).all()


def detail_row_state(session):
    """Rows incl. id/updated_at so an event-level import cannot silently rewrite them."""

    session.expire_all()
    rows = session.scalars(select(EventAttendance).order_by(EventAttendance.person_key)).all()
    return [
        (
            row.id,
            row.person_key,
            row.status,
            row.contact_id,
            row.match_method,
            row.guest_name,
            row.guest_company,
            row.merged_count,
            row.source_row,
            tuple(row.issue_codes or []),
            row.updated_at,
        )
        for row in rows
    ]


def business_state(session):
    """Order-independent final state: event columns + attendance details (no ids/timestamps)."""

    session.expire_all()
    events = session.scalars(select(Event).order_by(Event.natural_key)).all()
    attendance = session.scalars(
        select(EventAttendance).order_by(EventAttendance.person_key)
    ).all()
    return (
        [
            (
                event.natural_key,
                event.title,
                event.normalized_title,
                event.event_date.isoformat(),
                event.starts_at.isoformat(),
                event.ends_at.isoformat(),
                event.all_day,
                event.venue_text,
                event.event_type,
                event.format,
                event.host_type,
                event.registered_count,
                event.attended_count,
            )
            for event in events
        ],
        [
            (
                row.person_key,
                row.status,
                row.contact_id,
                row.match_method,
                row.guest_name,
                row.guest_company,
                row.merged_count,
                tuple(row.issue_codes or []),
            )
            for row in attendance
        ],
    )


def clear_business_rows(session) -> None:
    for model in (ImportIssue, ImportBatch, EventAttendance, Event):
        session.execute(delete(model))
    session.commit()


def test_event_level_after_attendee_level_warns_and_keeps_detail_counts(session, tmp_path):
    attendee_stats = run_csv(
        session, tmp_path, "attendees.csv", ATTENDEE_HEADERS, attendee_rows("4", "3")
    )
    attendee_issues = count_mismatches(session, attendee_stats)
    assert len(attendee_issues) == 2
    assert all(issue.row_number is None for issue in attendee_issues)  # batch-level
    before = detail_row_state(session)

    event_stats = run_csv(
        session, tmp_path, "events.csv", EVENT_HEADERS, event_rows("6", "5")
    )

    event = session.scalars(select(Event)).one()
    assert (event.registered_count, event.attended_count) == (3, 2)
    assert session.scalar(select(func.count()).select_from(EventAttendance)) == 4
    assert detail_row_state(session) == before  # no detail row was rewritten

    issues = count_mismatches(session, event_stats)
    assert len(issues) == 2
    assert {issue.field for issue in issues} == {"registered_count", "attended_count"}
    assert all(issue.severity == "warning" for issue in issues)
    assert all(issue.row_number == 2 for issue in issues)  # row-level
    by_field = {issue.field: issue for issue in issues}
    assert by_field["registered_count"].raw_value == "6/3"
    assert by_field["attended_count"].raw_value == "5/2"
    assert "已有参与人明细 3" in by_field["registered_count"].message
    assert "以明细为准" in by_field["registered_count"].message
    assert "已签到明细 2" in by_field["attended_count"].message


def test_attendee_level_after_event_level_warns_and_derives_from_details(session, tmp_path):
    event_stats = run_csv(
        session, tmp_path, "events.csv", EVENT_HEADERS, event_rows("6", "5")
    )
    event = session.scalars(select(Event)).one()
    assert (event.registered_count, event.attended_count) == (6, 5)
    assert count_mismatches(session, event_stats) == []

    attendee_stats = run_csv(
        session, tmp_path, "attendees.csv", ATTENDEE_HEADERS, attendee_rows("4", "3")
    )

    event = session.scalars(select(Event)).one()
    assert (event.registered_count, event.attended_count) == (3, 2)
    statuses = sorted(
        session.scalars(select(EventAttendance.status)).all()
    )
    assert statuses == ["attended", "attended", "cancelled", "registered"]

    issues = count_mismatches(session, attendee_stats)
    assert len(issues) == 2
    assert {issue.field for issue in issues} == {"registered_count", "attended_count"}
    assert all(issue.severity == "warning" for issue in issues)
    assert all(issue.row_number is None for issue in issues)  # batch-level
    by_field = {issue.field: issue for issue in issues}
    assert by_field["registered_count"].raw_value == "4/3"
    assert by_field["attended_count"].raw_value == "3/2"
    assert "参与人明细 3" in by_field["registered_count"].message
    assert "签到明细 2" in by_field["attended_count"].message


def test_both_import_orders_converge_to_same_database_state(session, tmp_path):
    run_csv(session, tmp_path, "a.csv", ATTENDEE_HEADERS, attendee_rows("4", "3"))
    run_csv(session, tmp_path, "e.csv", EVENT_HEADERS, event_rows("6", "5"))
    attendee_first = business_state(session)

    clear_business_rows(session)
    run_csv(session, tmp_path, "e2.csv", EVENT_HEADERS, event_rows("6", "5"))
    run_csv(session, tmp_path, "a2.csv", ATTENDEE_HEADERS, attendee_rows("4", "3"))
    event_first = business_state(session)

    assert attendee_first == event_first
    events, attendance = event_first
    assert len(events) == 1
    assert (events[0][-2], events[0][-1]) == (3, 2)
    assert len(attendance) == 4
    assert sum(1 for row in attendance if row[1] != "cancelled") == 3
    assert sum(1 for row in attendance if row[1] == "attended") == 2


def test_event_level_without_details_keeps_declared_counts(session, tmp_path):
    first = run_csv(
        session, tmp_path, "first.csv", EVENT_HEADERS, event_rows("18", "15")
    )
    event = session.scalars(select(Event)).one()
    assert (event.registered_count, event.attended_count) == (18, 15)
    assert count_mismatches(session, first) == []

    second = run_csv(
        session, tmp_path, "second.csv", EVENT_HEADERS, event_rows("20", "16")
    )
    assert session.scalar(select(func.count()).select_from(Event)) == 1
    assert session.scalar(select(func.count()).select_from(EventAttendance)) == 0
    session.expire_all()
    event = session.scalars(select(Event)).one()
    assert (event.registered_count, event.attended_count) == (20, 16)
    assert count_mismatches(session, second) == []


def test_detail_comparison_excludes_cancelled_and_equal_counts_are_quiet(session, tmp_path):
    attendee_stats = run_csv(
        session, tmp_path, "attendees.csv", ATTENDEE_HEADERS, attendee_rows("3", "2")
    )
    assert count_mismatches(session, attendee_stats) == []
    event = session.scalars(select(Event)).one()
    assert (event.registered_count, event.attended_count) == (3, 2)

    event_stats = run_csv(
        session, tmp_path, "events.csv", EVENT_HEADERS, event_rows("3", "2")
    )
    assert count_mismatches(session, event_stats) == []
    session.expire_all()
    event = session.scalars(select(Event)).one()
    assert (event.registered_count, event.attended_count) == (3, 2)
