"""AC3: unmatched rows become guests and never extend the contact table."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

from sqlalchemy import func, select

from app.mapper import EventRecordMapper
from app.models import Contact, EventAttendance, ImportBatch, ImportIssue

from conftest import FIXTURES, ORG_ID, SITE_ID
from helpers import write_csv

ATTENDEE_CSV = FIXTURES / "attendee_level.csv"
HEADERS = ["活动名称", "活动日期", "时间", "参与人姓名", "参与人企业", "参与人手机", "参与状态"]


def run(session, path):
    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(path)
    session.commit()
    return stats


def test_acceptance_3_unmatched_becomes_guest_without_new_contacts(session):
    before = session.scalar(select(func.count()).select_from(Contact))
    stats = run(session, ATTENDEE_CSV)
    after = session.scalar(select(func.count()).select_from(Contact))

    assert before == after == 24
    guests = session.scalars(
        select(EventAttendance).where(EventAttendance.contact_id.is_(None))
    ).all()
    assert len(guests) == 3
    labels = {(guest.guest_name, guest.guest_company) for guest in guests}
    assert ("邵岚", "云杉数据") in labels
    assert ("陈默", None) in labels
    assert all("ATTENDEE_UNMATCHED" in (guest.issue_codes or []) for guest in guests)

    batch = session.get(ImportBatch, stats.batch_id)
    issue_rows = session.scalars(
        select(ImportIssue).where(
            ImportIssue.batch_id == batch.id,
            ImportIssue.code == "ATTENDEE_UNMATCHED",
        )
    ).all()
    assert len(issue_rows) == 4


def test_repeat_run_never_creates_contacts(session):
    run(session, ATTENDEE_CSV)
    run(session, ATTENDEE_CSV)
    assert session.scalar(select(func.count()).select_from(Contact)) == 24


def test_phone_wins_over_wrong_name_and_company(session, tmp_path):
    path = write_csv(
        tmp_path / "phone-wins.csv",
        HEADERS,
        [["主题讲座", "2026-08-02", "14:00-16:00", "顾 行", "错的公司", "139-0000-2001", "已报名"]],
    )
    run(session, path)
    contact = session.scalar(select(Contact).where(Contact.phone_normalized == "13900002001"))
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.contact_id == contact.id
    assert attendance.match_method == "phone"


def test_name_and_company_fallback_when_phone_is_blank(session, tmp_path):
    path = write_csv(
        tmp_path / "name-company.csv",
        HEADERS,
        [["政策解读会", "2026-08-03", "10:00-11:00", "蒲月", "青禾设计", "", "已签到"]],
    )
    run(session, path)
    contact = session.scalar(select(Contact).where(Contact.full_name == "蒲月"))
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.contact_id == contact.id
    assert attendance.match_method == "name_company"


def test_name_without_company_is_guest(session, tmp_path):
    path = write_csv(
        tmp_path / "guest.csv",
        HEADERS,
        [["小型沙龙", "2026-08-04", "14:00-16:00", "蒲月", "", "", "已报名"]],
    )
    run(session, path)
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.contact_id is None
    assert attendance.guest_name == "蒲月"
    assert attendance.match_method == "guest"
    assert session.scalar(select(func.count()).select_from(Contact)) == 24


def test_unknown_phone_and_unknown_person_is_guest(session, tmp_path):
    path = write_csv(
        tmp_path / "unknown.csv",
        HEADERS,
        [["小型沙龙", "2026-08-05", "14:00-16:00", "吕青", "青禾设计", "13800009999", "已报名"]],
    )
    stats = run(session, path)
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.contact_id is None
    assert "ATTENDEE_UNMATCHED" in attendance.issue_codes
    assert stats.warnings >= 1


def test_unknown_status_is_recorded_and_defaults_to_registered(session, tmp_path):
    path = write_csv(
        tmp_path / "status.csv",
        HEADERS,
        [["小型沙龙", "2026-08-06", "14:00-16:00", "吕青", "青禾设计", "", "待确认"]],
    )
    run(session, path)
    attendance = session.scalars(select(EventAttendance)).one()
    assert attendance.status == "registered"
    batch = session.scalars(select(ImportBatch)).one()
    codes = [
        issue.code
        for issue in session.scalars(select(ImportIssue).where(ImportIssue.batch_id == batch.id))
    ]
    assert "STATUS_UNKNOWN" in codes
