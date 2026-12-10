"""Seed the fictional reference data used by the fixtures and the evidence runs."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from .models import Contact, MemberRosterBatch
from .text import match_key, normalize_company, normalize_phone


def seed_reference(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID | None,
    contacts_path: str | Path,
) -> int:
    """Insert the fictional contacts and one committed member-roster batch."""

    payload = json.loads(Path(contacts_path).read_text(encoding="utf-8"))
    for item in payload:
        company = item.get("company_name") or ""
        session.add(
            Contact(
                org_id=org_id,
                site_id=site_id,
                full_name=item["full_name"],
                phone_normalized=normalize_phone(item.get("phone")),
                company_name=company or None,
                company_key=normalize_company(company) or None,
                match_key=match_key(item["full_name"], company),
            )
        )
    session.add(
        MemberRosterBatch(
            org_id=org_id,
            site_id=site_id,
            source_type="member_roster",
            status="committed",
            row_count=len(payload),
            committed_at=datetime.now(timezone.utc),
        )
    )
    session.flush()
    return len(payload)
