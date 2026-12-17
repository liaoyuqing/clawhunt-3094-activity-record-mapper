"""EventRecordMapper: detect shape, parse events, match attendees, upsert."""

from __future__ import annotations

import csv
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Iterable, Sequence
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .columns import canonicalize, detect_shape
from .dates import DateParseError, parse_event_date
from .enums import (
    HOST_TYPE_ALIASES,
    EVENT_TYPE_ALIASES,
    FORMAT_ALIASES,
    STATUS_ALIASES,
    STATUS_PRIORITY,
    AttendanceStatus,
    BatchShape,
    BatchStatus,
    IssueCode,
    MatchMethod,
    Severity,
    SourceType,
)
from .models import (
    Contact,
    Event,
    EventAttendance,
    ImportBatch,
    ImportIssue,
    MemberRosterBatch,
)
from .text import (
    match_key,
    natural_key,
    normalize_company,
    normalize_name,
    normalize_phone,
    normalize_title,
)
from .timeparse import TimeParseError, TimeWindow, parse_time_window

LOGGER = logging.getLogger(__name__)
SHANGHAI = ZoneInfo("Asia/Shanghai")
HEADER_ROW_NUMBER = 1


class PreconditionError(RuntimeError):
    """Raised when the committed member-roster batch does not exist yet."""

    code = IssueCode.ROSTER_BATCH_MISSING.value


@dataclass(frozen=True)
class ParsedEvent:
    title: str
    normalized_title: str
    natural_key: str
    event_date: date
    window: TimeWindow
    event_type: str | None
    format: str | None
    host_type: str | None
    venue_text: str | None
    registered_count: int | None
    attended_count: int | None


@dataclass
class ImportStats:
    batch_id: uuid.UUID
    shape: str
    status: str
    rows: int
    events: int = 0
    events_created: int = 0
    events_updated: int = 0
    attendance: int = 0
    attendance_created: int = 0
    attendance_updated: int = 0
    merged_rows: int = 0
    errors: int = 0
    warnings: int = 0
    issues_by_code: dict[str, int] | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "batch_id": str(self.batch_id),
            "shape": self.shape,
            "status": self.status,
            "rows": self.rows,
            "events": self.events,
            "events_created": self.events_created,
            "events_updated": self.events_updated,
            "attendance": self.attendance,
            "attendance_created": self.attendance_created,
            "attendance_updated": self.attendance_updated,
            "merged_rows": self.merged_rows,
            "errors": self.errors,
            "warnings": self.warnings,
            "issues_by_code": dict(self.issues_by_code or {}),
        }


def _local_moment(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, tzinfo=SHANGHAI)


def highest_status(current: str, candidate: str) -> str:
    """Strongest attendance status: attended > registered > absent > cancelled."""

    if STATUS_PRIORITY[candidate] > STATUS_PRIORITY[current]:
        return candidate
    return current


_highest_status = highest_status  # kept for existing call sites

COUNTED_STATUSES = frozenset(
    {
        AttendanceStatus.ATTENDED.value,
        AttendanceStatus.REGISTERED.value,
        AttendanceStatus.ABSENT.value,
    }
)


def recompute_counts(statuses: Iterable[str]) -> tuple[int, int]:
    """Derive (registered_count, attended_count) from attendee detail rows.

    registered_count = number of non-cancelled rows (attended + registered +
    absent); cancelled rows never count. attended_count = number of attended
    rows. This is the detail-derived rule shared by both shapes: whenever an
    event has live event_attendance rows those derived counts are authoritative
    and declared columns are only compared against them. An event with no
    detail rows keeps its declared counts.
    """

    values = list(statuses)
    registered = sum(
        1 for status in values if status != AttendanceStatus.CANCELLED.value
    )
    attended = sum(
        1 for status in values if status == AttendanceStatus.ATTENDED.value
    )
    return registered, attended


def merge_status(current: str, candidate: str) -> str:
    """Pure merge rule: attended > registered > absent > cancelled."""

    return highest_status(current, candidate)


def recount(statuses: Iterable[str]) -> tuple[int, int]:
    """Pure count rule for attendee detail rows: (registered, attended)."""

    return recompute_counts(statuses)


def count_mismatch(declared: int | None, actual: int) -> bool:
    return declared is not None and declared != actual


NEW_MATCH = "new"


def resolve_contact(
    candidates: Sequence[Contact],
    phone: str | None,
    name: str,
    company: str,
) -> tuple[Contact | None, str]:
    """Pure contact resolution over candidate rows.

    Returns phone or name_company when a non-deleted candidate matches, else
    (None, "new"). A new result means the caller records a guest attendance
    row and must not create a contact row.
    """

    available = [c for c in candidates if getattr(c, "deleted_at", None) is None]
    if phone:
        for contact in available:
            if contact.phone_normalized == phone:
                return contact, MatchMethod.PHONE.value
    key = match_key(name, company)
    if key:
        for contact in available:
            if contact.match_key == key:
                return contact, MatchMethod.NAME_COMPANY.value
    return None, NEW_MATCH


def guest_person_key(name: str, company: str, phone: str | None) -> str:
    return f"g:{normalize_name(name) or phone or ''}|{normalize_company(company)}"


def contact_person_key(contact_id: uuid.UUID) -> str:
    return f"c:{contact_id}"


class EventRecordMapper:
    """Import one event-record sheet.

    The mapper is transactional from the caller's point of view: it flushes but
    never commits, so the caller decides whether the batch survives.
    """

    source_type = SourceType.EVENT_RECORD.value

    def __init__(
        self,
        session: Session,
        *,
        org_id: uuid.UUID,
        site_id: uuid.UUID | None = None,
        created_by: uuid.UUID | None = None,
    ) -> None:
        self.session = session
        self.org_id = org_id
        self.site_id = site_id
        self.created_by = created_by
        self._stats: ImportStats | None = None
        self._issue_counts: dict[str, int] = {}
        self._declared_counts: dict[uuid.UUID, tuple[int | None, int | None]] = {}
        self._created_keys: set[tuple[uuid.UUID, str]] = set()
        self._events_touched: set[uuid.UUID] = set()
        self._attendance_touched: set[uuid.UUID] = set()

    # ------------------------------------------------------------------ entry
    def run_file(self, path: str | Path, *, file_name: str | None = None) -> ImportStats:
        csv_path = Path(path)
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            rows = [row for row in reader if any(cell.strip() for cell in row)]
        if not rows:
            raise ValueError(f"{csv_path} contains no rows")
        headers = [str(cell) for cell in rows[0]]
        return self.run_rows(headers, rows[1:], file_name=file_name or csv_path.name)

    def run_rows(
        self,
        headers: Sequence[str],
        rows: Iterable[Sequence[str]],
        *,
        file_name: str = "<memory>",
    ) -> ImportStats:
        if not headers:
            raise ValueError("header row is empty")
        self._require_committed_roster()

        headers = [str(header) for header in headers]
        column_map = canonicalize(headers)
        data_rows = [list(row) for row in rows]
        shape, assumed = detect_shape(headers)

        batch = ImportBatch(
            org_id=self.org_id,
            site_id=self.site_id,
            created_by=self.created_by,
            source_type=self.source_type,
            shape=shape.value,
            status=BatchStatus.RUNNING.value,
            file_name=file_name,
            row_count=len(data_rows),
            started_at=datetime.now(timezone.utc),
        )
        self.session.add(batch)
        self.session.flush()

        stats = ImportStats(
            batch_id=batch.id,
            shape=shape.value,
            status=BatchStatus.RUNNING.value,
            rows=len(data_rows),
            issues_by_code=self._issue_counts,
        )
        self._stats = stats

        if assumed:
            self._issue(
                batch,
                IssueCode.SHAPE_ASSUMED,
                Severity.WARNING,
                "表头既没有参与人列也没有报名/签到人数列，按场次形态导入",
            )

        try:
            if shape is BatchShape.ATTENDEE_LEVEL:
                self._import_attendee_level(batch, data_rows, column_map)
            else:
                self._import_event_level(batch, data_rows, column_map)
            self._check_declared_counts(
                batch, recompute=shape is BatchShape.ATTENDEE_LEVEL
            )
        except Exception as exc:  # pragma: no cover - defensive path
            batch.status = BatchStatus.FAILED.value
            batch.error_message = str(exc)[:2000]
            batch.finished_at = datetime.now(timezone.utc)
            self.session.flush()
            stats.status = batch.status
            raise

        batch.status = BatchStatus.COMMITTED.value
        batch.finished_at = datetime.now(timezone.utc)
        batch.event_count = len(self._events_touched)
        batch.attendance_count = len(self._attendance_touched)
        batch.merged_rows = stats.merged_rows
        batch.error_count = stats.errors
        batch.warning_count = stats.warnings
        self.session.flush()

        stats.status = batch.status
        stats.events = len(self._events_touched)
        stats.attendance = len(self._attendance_touched)
        LOGGER.info(
            "imported %s: shape=%s rows=%s events=%s attendance=%s merged=%s warnings=%s errors=%s",
            file_name,
            stats.shape,
            stats.rows,
            stats.events,
            stats.attendance,
            stats.merged_rows,
            stats.warnings,
            stats.errors,
        )
        return stats

    # ------------------------------------------------------------- preconditions
    def _require_committed_roster(self) -> None:
        exists = self.session.scalar(
            select(MemberRosterBatch.id)
            .where(
                MemberRosterBatch.org_id == self.org_id,
                MemberRosterBatch.status == "committed",
                MemberRosterBatch.deleted_at.is_(None),
            )
            .limit(1)
        )
        if exists is None:
            raise PreconditionError(
                "ROSTER_BATCH_MISSING: 需要先有一份 committed 的会员名册批次"
            )

    # ------------------------------------------------------------------ shapes
    def _import_event_level(
        self,
        batch: ImportBatch,
        rows: Sequence[Sequence[str]],
        column_map: dict[str, int],
    ) -> None:
        for index, row in enumerate(rows):
            row_number = index + HEADER_ROW_NUMBER + 1
            record = self._record(row, column_map)
            parsed = self._parse_event(batch, record, row_number)
            if parsed is None:
                continue
            event, created = self._upsert_event(batch, parsed)
            self._events_touched.add(event.id)
            self._bump_event(created)
            detail_counts = self._detail_counts(event.id)
            if detail_counts is not None:
                actual_registered, actual_attended = detail_counts
                if count_mismatch(parsed.registered_count, actual_registered):
                    self._issue(
                        batch,
                        IssueCode.COUNT_MISMATCH,
                        Severity.WARNING,
                        f"报名人数 {parsed.registered_count} 与已有参与人明细 {actual_registered} 不一致，以明细为准",
                        row=row_number,
                        field="registered_count",
                        raw=f"{parsed.registered_count}/{actual_registered}",
                    )
                if count_mismatch(parsed.attended_count, actual_attended):
                    self._issue(
                        batch,
                        IssueCode.COUNT_MISMATCH,
                        Severity.WARNING,
                        f"签到人数 {parsed.attended_count} 与已签到明细 {actual_attended} 不一致，以明细为准",
                        row=row_number,
                        field="attended_count",
                        raw=f"{parsed.attended_count}/{actual_attended}",
                    )
            if (
                parsed.registered_count is not None
                and parsed.attended_count is not None
                and parsed.attended_count > parsed.registered_count
            ):
                self._issue(
                    batch,
                    IssueCode.COUNT_MISMATCH,
                    Severity.WARNING,
                    f"签到人数 {parsed.attended_count} 大于报名人数 {parsed.registered_count}",
                    row=row_number,
                    field="attended_count",
                    raw=f"{parsed.registered_count}/{parsed.attended_count}",
                )

    def _import_attendee_level(
        self,
        batch: ImportBatch,
        rows: Sequence[Sequence[str]],
        column_map: dict[str, int],
    ) -> None:
        for index, row in enumerate(rows):
            row_number = index + HEADER_ROW_NUMBER + 1
            record = self._record(row, column_map)
            parsed = self._parse_event(batch, record, row_number)
            if parsed is None:
                continue
            event, created = self._upsert_event(batch, parsed)
            self._events_touched.add(event.id)
            self._bump_event(created)
            self._declared_counts[event.id] = (
                parsed.registered_count,
                parsed.attended_count,
            )
            self._import_attendee(batch, event, record, row_number)

    def _import_attendee(
        self,
        batch: ImportBatch,
        event: Event,
        record: dict[str, str],
        row_number: int,
    ) -> None:
        name = record.get("attendee_name", "").strip()
        company = record.get("attendee_company", "").strip()
        phone_raw = record.get("attendee_phone", "").strip()
        phone = normalize_phone(phone_raw)
        status, status_known = self._parse_status(batch, record.get("attendance_status", ""), row_number)

        if not name and not phone_raw:
            self._issue(
                batch,
                IssueCode.REQUIRED_FIELD_MISSING,
                Severity.ERROR,
                "参与人姓名与参与人手机均为空，无法定位参与人",
                row=row_number,
                field="attendee_name",
            )
            return

        contact, method = self._match_contact(name, company, phone)
        issue_codes: list[str] = []
        if not status_known:
            issue_codes.append(IssueCode.STATUS_UNKNOWN.value)
        if contact is None:
            issue_codes.append(IssueCode.ATTENDEE_UNMATCHED.value)
            self._issue(
                batch,
                IssueCode.ATTENDEE_UNMATCHED,
                Severity.WARNING,
                f"参与人 {name or phone_raw} 未匹配到联系人，按访客记录导入",
                row=row_number,
                field="attendee_name",
                raw=name or phone_raw,
            )
            person_key = guest_person_key(name, company, phone)
            guest_name = name or None
            guest_company = company or None
        else:
            person_key = contact_person_key(contact.id)
            guest_name = None
            guest_company = None

        self._upsert_attendance(
            batch=batch,
            event=event,
            person_key=person_key,
            status=status,
            method=method,
            contact_id=contact.id if contact else None,
            guest_name=guest_name,
            guest_company=guest_company,
            issue_codes=issue_codes,
            row_number=row_number,
        )

    def _match_contact(
        self,
        name: str,
        company: str,
        phone: str | None,
    ) -> tuple[Contact | None, str]:
        if phone:
            contact = self.session.scalar(
                select(Contact).where(
                    Contact.org_id == self.org_id,
                    Contact.phone_normalized == phone,
                    Contact.deleted_at.is_(None),
                )
            )
            if contact is not None:
                return contact, MatchMethod.PHONE.value
        key = match_key(name, company)
        if key:
            contact = self.session.scalar(
                select(Contact).where(
                    Contact.org_id == self.org_id,
                    Contact.match_key == key,
                    Contact.deleted_at.is_(None),
                )
            )
            if contact is not None:
                return contact, MatchMethod.NAME_COMPANY.value
        return None, MatchMethod.GUEST.value

    def _upsert_attendance(
        self,
        *,
        batch: ImportBatch,
        event: Event,
        person_key: str,
        status: str,
        method: str,
        contact_id: uuid.UUID | None,
        guest_name: str | None,
        guest_company: str | None,
        issue_codes: list[str],
        row_number: int,
    ) -> None:
        attendance = self.session.scalar(
            select(EventAttendance).where(
                EventAttendance.event_id == event.id,
                EventAttendance.person_key == person_key,
            )
        )
        if attendance is None:
            attendance = EventAttendance(
                org_id=self.org_id,
                site_id=self.site_id,
                created_by=self.created_by,
                event_id=event.id,
                contact_id=contact_id,
                guest_name=guest_name,
                guest_company=guest_company,
                status=status,
                match_method=method,
                person_key=person_key,
                issue_codes=sorted(set(issue_codes)),
                source_row=row_number,
                source_batch_id=batch.id,
            )
            self.session.add(attendance)
            self.session.flush()
            self._stats.attendance_created += 1  # type: ignore[union-attr]
            self._created_keys.add((event.id, person_key))
        else:
            if attendance.deleted_at is not None:
                attendance.deleted_at = None
            if (event.id, person_key) in self._created_keys:
                # A second (third, ...) row for somebody this batch just created.
                self._stats.merged_rows += 1  # type: ignore[union-attr]
                attendance.merged_count += 1
            else:
                self._stats.attendance_updated += 1  # type: ignore[union-attr]
            attendance.status = merge_status(attendance.status, status)
            attendance.match_method = method or attendance.match_method
            attendance.contact_id = contact_id or attendance.contact_id
            attendance.guest_name = attendance.guest_name or guest_name
            attendance.guest_company = attendance.guest_company or guest_company
            codes = list(attendance.issue_codes or [])
            for code in issue_codes:
                if code not in codes:
                    codes.append(code)
            attendance.issue_codes = codes
            self.session.flush()

        self._attendance_touched.add(attendance.id)

    # ------------------------------------------------------------------ events
    def _parse_event(
        self,
        batch: ImportBatch,
        record: dict[str, str],
        row_number: int,
    ) -> ParsedEvent | None:
        title = record.get("title", "").strip()
        raw_date = record.get("event_date", "").strip()
        if not title or not raw_date:
            missing = [
                label
                for value, label in ((title, "活动名称"), (raw_date, "活动日期"))
                if not value
            ]
            self._issue(
                batch,
                IssueCode.REQUIRED_FIELD_MISSING,
                Severity.ERROR,
                f"缺少必填列：{'、'.join(missing)}",
                row=row_number,
                field="title" if not title else "event_date",
            )
            return None
        try:
            event_date = parse_event_date(raw_date)
        except DateParseError as exc:
            self._issue(
                batch,
                IssueCode.DATE_INVALID,
                Severity.ERROR,
                str(exc),
                row=row_number,
                field="event_date",
                raw=raw_date,
            )
            return None

        window = self._resolve_window(batch, record, row_number)
        if window is None:
            return None

        event_type = self._map_enum(
            batch,
            record.get("event_type", ""),
            EVENT_TYPE_ALIASES,
            "event_type",
            row_number,
        )
        event_format = self._map_enum(
            batch,
            record.get("format", ""),
            FORMAT_ALIASES,
            "format",
            row_number,
        )
        host_type = self._map_enum(
            batch,
            record.get("host_type", ""),
            HOST_TYPE_ALIASES,
            "host_type",
            row_number,
        )
        venue_text = record.get("venue", "").strip() or None
        registered = self._parse_count(batch, record.get("registered_count", ""), "registered_count", row_number)
        attended = self._parse_count(batch, record.get("attended_count", ""), "attended_count", row_number)

        normalized = normalize_title(title)
        key = natural_key(title, event_date, window.starts)
        return ParsedEvent(
            title=title,
            normalized_title=normalized,
            natural_key=key,
            event_date=event_date,
            window=window,
            event_type=event_type,
            format=event_format,
            host_type=host_type,
            venue_text=venue_text,
            registered_count=registered,
            attended_count=attended,
        )

    def _resolve_window(
        self,
        batch: ImportBatch,
        record: dict[str, str],
        row_number: int,
    ) -> TimeWindow | None:
        start_raw = record.get("start_time", "").strip()
        end_raw = record.get("end_time", "").strip()
        time_text = record.get("time_text", "").strip()

        try:
            if start_raw and end_raw:
                starts = parse_time_window(start_raw).starts
                ends = parse_time_window(end_raw).starts
                all_day = "全天" in time_text
                if ends <= starts:
                    raise TimeParseError(f"end {ends:%H:%M} is not after start {starts:%H:%M}")
                return TimeWindow(starts=starts, ends=ends, all_day=all_day)
            if start_raw:
                window = parse_time_window(start_raw)
                return TimeWindow(
                    starts=window.starts,
                    ends=window.ends,
                    all_day=window.all_day,
                    inferred_end=True,
                )
            if time_text:
                window = parse_time_window(time_text)
                if window.inferred_end:
                    self._issue(
                        batch,
                        IssueCode.TIME_END_INFERRED,
                        Severity.WARNING,
                        f"只有开始时间，结束时按默认 {120} 分钟补齐",
                        row=row_number,
                        field="time_text",
                        raw=time_text,
                    )
                return window
        except TimeParseError as exc:
            self._issue(
                batch,
                IssueCode.TIME_RANGE_INVALID,
                Severity.ERROR,
                str(exc),
                row=row_number,
                field="time_text",
                raw=time_text or f"{start_raw}-{end_raw}",
            )
            return None

        self._issue(
            batch,
            IssueCode.TIME_RANGE_INVALID,
            Severity.ERROR,
            "时间列为空，无法确定场次起止时间",
            row=row_number,
            field="time_text",
        )
        return None

    def _detail_counts(self, event_id: uuid.UUID) -> tuple[int, int] | None:
        """Return counts derived from live detail rows, or None when there are none.

        Shared by both shapes: non-cancelled rows count as registered, attended
        rows count as attended, soft-deleted rows are ignored. An empty row set
        means the event has no detail, so its declared counts stay in force.
        """

        statuses = self.session.scalars(
            select(EventAttendance.status).where(
                EventAttendance.event_id == event_id,
                EventAttendance.deleted_at.is_(None),
            )
        ).all()
        if not statuses:
            return None
        return recount(statuses)

    def _upsert_event(self, batch: ImportBatch, parsed: ParsedEvent) -> tuple[Event, bool]:
        event = self.session.scalar(
            select(Event).where(
                Event.org_id == self.org_id,
                Event.natural_key == parsed.natural_key,
            )
        )
        starts_at = _local_moment(parsed.event_date, parsed.window.starts)
        ends_at = _local_moment(parsed.event_date, parsed.window.ends)
        created = event is None
        if event is None:
            event = Event(
                org_id=self.org_id,
                site_id=self.site_id,
                created_by=self.created_by,
                natural_key=parsed.natural_key,
                title=parsed.title,
                normalized_title=parsed.normalized_title,
                event_date=parsed.event_date,
                starts_at=starts_at,
                ends_at=ends_at,
                all_day=parsed.window.all_day,
                venue_text=parsed.venue_text,
                event_type=parsed.event_type,
                format=parsed.format,
                host_type=parsed.host_type,
                registered_count=parsed.registered_count,
                attended_count=parsed.attended_count,
                source_batch_id=batch.id,
            )
            self.session.add(event)
        else:
            event.deleted_at = None
            event.title = parsed.title
            event.normalized_title = parsed.normalized_title
            event.event_date = parsed.event_date
            event.starts_at = starts_at
            event.ends_at = ends_at
            event.all_day = parsed.window.all_day
            if parsed.venue_text is not None:
                event.venue_text = parsed.venue_text
            if parsed.event_type is not None:
                event.event_type = parsed.event_type
            if parsed.format is not None:
                event.format = parsed.format
            if parsed.host_type is not None:
                event.host_type = parsed.host_type
            detail_counts = self._detail_counts(event.id)
            if detail_counts is None:
                if parsed.registered_count is not None:
                    event.registered_count = parsed.registered_count
                if parsed.attended_count is not None:
                    event.attended_count = parsed.attended_count
            else:
                # Detail rows are authoritative whichever shape or order
                # created them; declared counts are only compared, never written.
                event.registered_count, event.attended_count = detail_counts
            event.source_batch_id = batch.id
        self.session.flush()
        return event, created

    # ------------------------------------------------------------- counts/checks
    def _check_declared_counts(
        self, batch: ImportBatch, *, recompute: bool = False
    ) -> None:
        """Compare attendee_level declared counts with the batch's final details.

        For attendee_level (recompute=True) the stored counts are derived from
        the detail rows: registered_count counts non-cancelled rows, so
        cancelled rows are excluded; attended_count counts attended rows.
        These checks are batch-level (row_number is None). Event-level rows
        compare declared counts against existing detail rows right after their
        own upsert, recorded with that row's row_number; this method does not
        own the event_level declared comparison.
        """

        for event_id, (declared_registered, declared_attended) in self._declared_counts.items():
            statuses = self.session.scalars(
                select(EventAttendance.status).where(
                    EventAttendance.event_id == event_id,
                    EventAttendance.deleted_at.is_(None),
                )
            ).all()
            actual_registered, actual_attended = recount(statuses)
            if count_mismatch(declared_registered, actual_registered):
                self._issue(
                    batch,
                    IssueCode.COUNT_MISMATCH,
                    Severity.WARNING,
                    f"报名人数 {declared_registered} 与参与人明细 {actual_registered} 不一致",
                    field="registered_count",
                    raw=f"{declared_registered}/{actual_registered}",
                )
            if count_mismatch(declared_attended, actual_attended):
                self._issue(
                    batch,
                    IssueCode.COUNT_MISMATCH,
                    Severity.WARNING,
                    f"签到人数 {declared_attended} 与签到明细 {actual_attended} 不一致",
                    field="attended_count",
                    raw=f"{declared_attended}/{actual_attended}",
                )
            if recompute:
                event = self.session.get(Event, event_id)
                if event is not None:
                    event.registered_count = actual_registered
                    event.attended_count = actual_attended

    # ----------------------------------------------------------------- helpers
    def _record(self, row: Sequence[str], column_map: dict[str, int]) -> dict[str, str]:
        record: dict[str, str] = {}
        for canonical, index in column_map.items():
            value = row[index] if index < len(row) else ""
            record[canonical] = str(value or "").strip()
        return record

    def _parse_count(
        self,
        batch: ImportBatch,
        raw: str,
        field: str,
        row_number: int,
    ) -> int | None:
        text = (raw or "").strip()
        if text in {"", "-", "—", "无", "/", "N/A", "n/a"}:
            return None
        digits = re.sub(r"[,，\s]", "", text)
        if digits.isdigit():
            return int(digits)
        self._issue(
            batch,
            IssueCode.COUNT_INVALID,
            Severity.WARNING,
            f"{field} 不是整数：{text}",
            row=row_number,
            field=field,
            raw=text,
        )
        return None

    def _map_enum(
        self,
        batch: ImportBatch,
        raw: str,
        aliases: dict[str, str],
        field: str,
        row_number: int,
    ) -> str | None:
        text = (raw or "").strip()
        if not text:
            return None
        mapped = aliases.get(text)
        if mapped is not None:
            return mapped
        self._issue(
            batch,
            IssueCode.ENUM_UNKNOWN,
            Severity.WARNING,
            f"{field} 未识别：{text}，记 other",
            row=row_number,
            field=field,
            raw=text,
        )
        return "other"

    def _parse_status(
        self,
        batch: ImportBatch,
        raw: str,
        row_number: int,
    ) -> tuple[str, bool]:
        text = (raw or "").strip()
        mapped = STATUS_ALIASES.get(text)
        if mapped is not None:
            return mapped, True
        self._issue(
            batch,
            IssueCode.STATUS_UNKNOWN,
            Severity.WARNING,
            f"参与状态未识别：{text or '(空)'}，按已报名处理",
            row=row_number,
            field="attendance_status",
            raw=text,
        )
        return AttendanceStatus.REGISTERED.value, False

    def _bump_event(self, created: bool) -> None:
        if created:
            self._stats.events_created += 1  # type: ignore[union-attr]
        else:
            self._stats.events_updated += 1  # type: ignore[union-attr]

    def _issue(
        self,
        batch: ImportBatch,
        code: IssueCode,
        severity: Severity,
        message: str,
        *,
        row: int | None = None,
        field: str | None = None,
        raw: str | None = None,
    ) -> None:
        issue = ImportIssue(
            org_id=self.org_id,
            site_id=self.site_id,
            created_by=self.created_by,
            batch_id=batch.id,
            row_number=row,
            code=code.value,
            severity=severity.value,
            field=field,
            message=message,
            raw_value=raw,
        )
        self.session.add(issue)
        self._issue_counts[code.value] = self._issue_counts.get(code.value, 0) + 1
        stats = self._stats
        if stats is not None:
            if severity is Severity.ERROR:
                stats.errors += 1
            else:
                stats.warnings += 1


def record_failed_import(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID | None,
    created_by: uuid.UUID | None = None,
    file_name: str,
    headers: Sequence[str] | None = None,
    row_count: int = 0,
    error: BaseException,
) -> ImportBatch:
    """Persist a failed batch in its own transaction.

    Called after the import transaction was rolled back, so no event or
    attendance row from the failed run survives; only the batch marker with
    error_message is written.
    """

    shape = BatchShape.EVENT_LEVEL
    if headers:
        shape, _ = detect_shape([str(header) for header in headers])
    now = datetime.now(timezone.utc)
    batch = ImportBatch(
        org_id=org_id,
        site_id=site_id,
        created_by=created_by,
        source_type=SourceType.EVENT_RECORD.value,
        shape=shape.value,
        status=BatchStatus.FAILED.value,
        file_name=file_name,
        row_count=row_count,
        error_message=str(error)[:2000],
        started_at=now,
        finished_at=now,
    )
    session.add(batch)
    session.flush()
    return batch
