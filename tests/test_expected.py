"""Compare both fixtures with their published answer files."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

import pytest

import json
from collections import Counter
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.mapper import EventRecordMapper
from app.models import Contact, Event, EventAttendance, ImportBatch, ImportIssue

from conftest import FIXTURES, ORG_ID, SITE_ID

SHANGHAI = ZoneInfo("Asia/Shanghai")
EVENT_CASES = [
    ("event_level.csv", "expected_event_level.json"),
    ("attendee_level.csv", "expected_attendee_level.json"),
]


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def event_view(session) -> list[dict]:
    events = session.scalars(select(Event)).all()
    rows = [
        {
            "title": event.title,
            "date": event.event_date.isoformat(),
            "starts": event.starts_at.astimezone(SHANGHAI).strftime("%H:%M"),
            "ends": event.ends_at.astimezone(SHANGHAI).strftime("%H:%M"),
            "all_day": bool(event.all_day),
            "event_type": event.event_type,
            "format": event.format,
            "host_type": event.host_type,
            "venue": event.venue_text,
            "registered_count": event.registered_count,
            "attended_count": event.attended_count,
        }
        for event in events
    ]
    return sorted(rows, key=lambda row: (row["date"], row["starts"], row["title"]))


def attendance_view(session) -> list[dict]:
    titles = {event.id: event.title for event in session.scalars(select(Event))}
    rows = session.execute(
        select(EventAttendance, Contact)
        .select_from(EventAttendance)
        .join(Contact, EventAttendance.contact_id == Contact.id, isouter=True)
    ).all()
    result = []
    for attendance, contact in rows:
        result.append(
            {
                "event": titles[attendance.event_id],
                "person": contact.full_name if contact else attendance.guest_name,
                "company": (contact.company_name if contact else attendance.guest_company) or "",
                "status": attendance.status,
                "match_method": attendance.match_method,
            }
        )
    return sorted(result, key=lambda row: (row["event"], row["person"]))


@pytest.mark.parametrize(("csv_name", "expected_name"), EVENT_CASES)
def test_fixtures_match_expected_answers(session, csv_name, expected_name):
    expected = load(expected_name)
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(
        FIXTURES / csv_name
    )
    session.commit()
    batch = session.get(ImportBatch, stats.batch_id)

    assert batch.shape == expected["shape"]
    assert stats.rows == expected["source_rows"]
    assert stats.events == expected["event_count"]
    assert stats.attendance == expected["attendance_count"]
    assert stats.merged_rows == expected["merged_rows"]
    assert batch.merged_rows == expected["merged_rows"]
    assert event_view(session) == sorted(
        expected["events"], key=lambda row: (row["date"], row["starts"], row["title"])
    )
    assert attendance_view(session) == sorted(
        expected["attendance"], key=lambda row: (row["event"], row["person"])
    )

    issues = session.scalars(
        select(ImportIssue).where(ImportIssue.batch_id == batch.id)
    ).all()
    expected_counts = Counter({item["code"]: item["count"] for item in expected["issues"]})
    assert Counter(issue.code for issue in issues) == expected_counts
    for item in expected["issues"]:
        if item["rows"]:
            actual_rows = sorted(
                issue.row_number for issue in issues if issue.code == item["code"]
            )
            assert actual_rows == item["rows"]

    assert session.scalar(select(func.count()).select_from(Contact)) == 24
