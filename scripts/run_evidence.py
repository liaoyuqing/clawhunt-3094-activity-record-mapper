"""Regenerate the UTF-8 evidence transcripts under docs/checks/.

Usage::

    python scripts/run_evidence.py

When DATABASE_URL and MAPPER_TEST_SCHEMA are set, the script first provisions
the fixed test schema (CREATE SCHEMA IF NOT EXISTS + tables) and then runs
python -m alembic upgrade head with search_path pinned to that schema, so the
migrations are the single source of table DDL.  The schema is left in place.
"""

from __future__ import annotations

import compileall
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "docs" / "checks"


def _run(command: list[str], log_name: str, env: dict[str, str] | None = None) -> int:
    env = dict(env or os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
    )
    payload = completed.stdout + completed.stderr
    CHECKS.mkdir(parents=True, exist_ok=True)
    (CHECKS / log_name).write_bytes(payload)
    print(f"{log_name}: exit={completed.returncode}")
    return completed.returncode


def _bootstrap_database() -> int:
    schema = os.environ.get("MAPPER_TEST_SCHEMA")
    if not os.environ.get("DATABASE_URL") or not schema:
        print("database bootstrap skipped: DATABASE_URL / MAPPER_TEST_SCHEMA not set")
        return 0
    created = _run(
        [
            sys.executable,
            "scripts/setup_test_schema.py",
            "--schema",
            schema,
            "--create-only",
        ],
        "log-07-schema.txt",
    )
    if created != 0:
        return created
    return _run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        "log-08-alembic.txt",
    )


def main() -> int:
    offline_env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("DATABASE_URL", "MAPPER_TEST_SCHEMA")
    }
    offline = _run(
        [sys.executable, "-m", "pytest", "tests", "-q", "-m", "not db"],
        "log-06-offline.txt",
        env=offline_env,
    )
    bootstrap = _bootstrap_database()
    full = _run([sys.executable, "-m", "pytest", "-q"], "log-01-pytest.txt")

    lines = []
    ok = True
    for directory in ("app", "scripts", "tests", "migrations"):
        ok = compileall.compile_dir(str(ROOT / directory), quiet=2) and ok
        lines.append(f"compileall {directory}: {'OK' if ok else 'FAILED'}")
    (CHECKS / "log-05-compile.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("log-05-compile.txt: compileall", "OK" if ok else "FAILED")
    return 0 if (offline == 0 and bootstrap == 0 and full == 0 and ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
