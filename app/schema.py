"""One-off schema helpers used by the tests and the evidence scripts."""

from __future__ import annotations

import re

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .models import Base

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,47}$")


def _check(name: str) -> str:
    if not _NAME_RE.fullmatch(name):
        raise ValueError(f"unsafe schema name: {name!r}")
    return name


def create_schema(engine: Engine, schema: str) -> None:
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{_check(schema)}"'))


def drop_schema(engine: Engine, schema: str) -> None:
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA IF EXISTS "{_check(schema)}" CASCADE'))


def create_tables(engine: Engine) -> None:
    Base.metadata.create_all(engine)
