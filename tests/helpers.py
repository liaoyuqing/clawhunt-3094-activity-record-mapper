"""Small helpers shared by the test modules."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence


def csv_text(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    return "\n".join(",".join(row) for row in [list(headers)] + [list(r) for r in rows]) + "\n"


def write_csv(path: Path, headers: Sequence[str], rows: Sequence[Sequence[str]]) -> Path:
    path.write_text(csv_text(headers, rows), encoding="utf-8")
    return path
