"""SQLAlchemy models for the importer and the S2-CRM objects it writes to."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class CommonColumns:
    """Conventions shared by every business table in the platform."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MemberRosterBatch(Base, CommonColumns):
    """Committed member-roster batch; the importer refuses to run without one."""

    __tablename__ = "member_roster_batch"

    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="member_roster")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="committed")
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class Contact(Base, CommonColumns):
    """S2-CRM contact stub: only the columns the matcher reads."""

    __tablename__ = "contact"
    __table_args__ = (
        UniqueConstraint("org_id", "phone_normalized", name="uq_contact_org_phone"),
        UniqueConstraint("org_id", "match_key", name="uq_contact_org_match_key"),
    )

    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_normalized: Mapped[str | None] = mapped_column(String(32), nullable=True)
    company_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    company_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    match_key: Mapped[str | None] = mapped_column(String(320), nullable=True)


class ImportBatch(Base, CommonColumns):
    __tablename__ = "import_batch"

    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="event_record")
    shape: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    file_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attendance_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    merged_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warning_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    issues: Mapped[list["ImportIssue"]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="ImportIssue.row_number",
        lazy="selectin",
    )


class ImportIssue(Base, CommonColumns):
    __tablename__ = "import_issue"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("import_batch.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    field: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text, nullable=True)

    batch: Mapped[ImportBatch] = relationship(back_populates="issues")


class Event(Base, CommonColumns):
    __tablename__ = "event"
    __table_args__ = (
        UniqueConstraint("org_id", "natural_key", name="uq_event_org_natural_key"),
    )

    natural_key: Mapped[str] = mapped_column(String(400), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_title: Mapped[str] = mapped_column(String(300), nullable=False)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    venue_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    event_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    format: Mapped[str | None] = mapped_column(String(32), nullable=True)
    host_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    registered_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attended_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)

    attendances: Mapped[list["EventAttendance"]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )


class EventAttendance(Base, CommonColumns):
    __tablename__ = "event_attendance"
    __table_args__ = (
        UniqueConstraint("event_id", "person_key", name="uq_attendance_event_person"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("event.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contact.id", ondelete="SET NULL"), nullable=True, index=True
    )
    guest_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    guest_company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    match_method: Mapped[str] = mapped_column(String(32), nullable=False)
    person_key: Mapped[str] = mapped_column(String(400), nullable=False)
    issue_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    source_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    merged_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)

    event: Mapped[Event] = relationship(back_populates="attendances")
