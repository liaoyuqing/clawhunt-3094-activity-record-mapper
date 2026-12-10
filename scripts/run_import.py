"""Evidence runner: import a fixture into a throwaway schema and print a summary.

Usage (PowerShell)::

    $env:DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME"
    python scripts/run_import.py --file fixtures/event_record/event_level.csv

Safety: only a schema matching ^import3094_[0-9a-f]{8}$ that this process
created is dropped; --keep-schema leaves it behind for debugging.
"""

from __future__ import annotations

import argparse
import csv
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
from app.mapper import EventRecordMapper, record_failed_import  # noqa: E402
from app.models import Contact, Event, EventAttendance  # noqa: E402
from app.schema import (  # noqa: E402
    create_schema,
    create_tables,
    drop_schema,
    new_schema_name,
)

ORG_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-000000003094")
SITE_ID = uuid.UUID("6f1d6f0e-0000-4000-8000-00000000a094")


def _read_headers(path: str) -> list[str] | None:
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.reader(handle):
                if any(cell.strip() for cell in row):
                    return [str(cell) for cell in row]
    except OSError:
        return None
    return None


def _record_failure(session: Session, path: str, file_name: str, error: BaseException):
    batch = record_failed_import(
        session,
        org_id=ORG_ID,
        site_id=SITE_ID,
        file_name=file_name,
        headers=_read_headers(path),
        row_count=0,
        error=error,
    )
    session.commit()
    return batch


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

    schema = args.schema or new_schema_name()
    admin = make_engine(dsn)
    engine = None
    created = False
    exit_code = 0
    try:
        create_schema(admin, schema)
        created = True
        engine = make_engine(dsn, schema=schema)
        create_tables(engine)
        with Session(engine) as session:
            seeded = seed_reference(
                session,
                org_id=ORG_ID,
                site_id=SITE_ID,
                contacts_path=args.contacts,
            )
            session.commit()
            emit(f"schema={schema} seeded_contacts={seeded}")
            for run_index in range(1, max(args.repeat, 1) + 1):
                try:
                    stats = EventRecordMapper(session, org_id=ORG_ID, site_id=SITE_ID).run_file(
                        args.file
                    )
                    session.commit()
                except Exception as exc:
                    session.rollback()
                    try:
                        batch = _record_failure(
                            session, args.file, Path(args.file).name, exc
                        )
                        emitted = f"failed_batch={batch.id}"
                    except Exception as record_exc:
                        emitted = f"failed_batch=unavailable ({record_exc})"
                    emit(f"run={run_index} status=failed error={exc} {emitted}")
                    exit_code = 1
                    break
                emit(f"run={run_index} " + json.dumps(stats.as_dict(), ensure_ascii=False))

            if exit_code == 0:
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
    except Exception as exc:
        emit(f"fatal: {exc}")
        exit_code = 1
    finally:
        if engine is not None:
            engine.dispose()
        if created:
            if args.keep_schema:
                emit(f"schema={schema} dropped=false kept_for_debugging=true")
            else:
                try:
                    drop_schema(admin, schema)
                    emit(f"schema={schema} dropped=true")
                except Exception as exc:
                    emit(f"schema={schema} dropped=false error={exc}")
                    exit_code = exit_code or 1
        admin.dispose()
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
