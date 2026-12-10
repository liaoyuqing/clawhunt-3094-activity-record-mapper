"""Evidence runner: import a fixture into a throwaway schema and print a summary.

Usage (PowerShell)::

    $env:DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME"
    python scripts/run_import.py --file fixtures/event_record/event_level.csv
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import make_engine  # noqa: E402
from app.demo import seed_reference  # noqa: E402
from app.mapper import EventRecordMapper  # noqa: E402
from app.models import Contact, Event, EventAttendance  # noqa: E402
from app.schema import create_schema, create_tables, drop_schema  # noqa: E402

ORG_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-000000003094")
SITE_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-00000000a094")
SHANGHAI_OFFSET = "+08:00"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--schema", default=None)
    parser.add_argument("--keep-schema", action="store_true")
    parser.add_argument(
        "--contacts",
        default=str(ROOT / "fixtures" / "event_record" / "contacts.json"),
    )
    parser.add_argument("--repeat", type=int, default=1, help="import the same file N times")
    parser.add_argument("--log", default=None, help="also write the UTF-8 console transcript here")
    args = parser.parse_args()

    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2

    lines: list[str] = []
    log_path = Path(args.log) if args.log else None

    def emit(text: str) -> None:
        print(text)
        lines.append(text)

    schema = args.schema or f"import3094_{uuid.uuid4().hex[:8]}"
    admin = make_engine(dsn)
    create_schema(admin, schema)
    engine = make_engine(dsn, schema=schema)
    try:
        create_tables(engine)
        with Session(engine) as session:
            seeded = seed_reference(
                session,
                org_id=ORG_ID,
                site_id=SITE_ID,
                contacts_path=args.contacts,
            )
            emit(f"schema={schema} seeded_contacts={seeded}")
            first = None
            for run_index in range(1, max(args.repeat, 1) + 1):
                stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(
                    args.file
                )
                session.commit()
                first = first or stats
                emit(f"run={run_index} " + json.dumps(stats.as_dict(), ensure_ascii=False))

            session.expire_all()
            events = session.scalars(
                select(Event).order_by(Event.starts_at, Event.title)
            ).all()
            attendances = session.scalars(select(EventAttendance)).all()
            contacts = session.scalars(select(Contact)).all()
            emit(f"contacts={len(contacts)} events={len(events)} attendance={len(attendances)}")
            emit("title | date | start-end | all_day | type/format/host | registered/attended")
            for event in events:
                starts = event.starts_at.strftime("%H:%M")
                ends = event.ends_at.strftime("%H:%M")
                emit(
                    f"{event.title} | {event.event_date.isoformat()} | {starts}-{ends} | "
                    f"{str(event.all_day).lower()} | "
                    f"{event.event_type}/{event.format}/{event.host_type} | "
                    f"{event.registered_count}/{event.attended_count}"
                )
        if not args.keep_schema:
            drop_schema(admin, schema)
            emit(f"schema={schema} dropped=true")
        else:
            emit(f"schema={schema} dropped=false")
    finally:
        engine.dispose()
        admin.dispose()
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())