"""Regenerate the UTF-8 evidence transcripts under docs/checks/.

Usage::

    python scripts/run_evidence.py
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


def main() -> int:
    offline_env = {key: value for key, value in os.environ.items() if key != "DATABASE_URL"}
    offline = _run(
        [sys.executable, "-m", "pytest", "tests", "-q", "-m", "not db"],
        "log-06-offline.txt",
        env=offline_env,
    )
    full = _run([sys.executable, "-m", "pytest", "-q"], "log-01-pytest.txt")

    lines = []
    ok = True
    for directory in ("app", "scripts", "tests"):
        ok = compileall.compile_dir(str(ROOT / directory), quiet=2) and ok
        lines.append(f"compileall {directory}: {'OK' if ok else 'FAILED'}")
    (CHECKS / "log-05-compile.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("log-05-compile.txt: compileall", "OK" if ok else "FAILED")
    return 0 if (offline == 0 and full == 0 and ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
