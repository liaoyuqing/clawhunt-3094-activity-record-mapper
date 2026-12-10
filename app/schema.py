"""Schema helpers shared by the tests and the evidence scripts.

The caller owns the schema lifecycle: this module only creates a schema when it
is absent and creates the tables inside it.  It contains no destructive DDL.
"""

from __future__ import annotations

import re

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .models import Base


class SchemaSafetyError(RuntimeError):
    """Raised when a schema name cannot safely be used."""


_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_RESERVED = {"public", "pg_catalog", "information_schema"}


def validate_schema_name(name: str) -> str:
    """Accept a plain SQL identifier, refuse system schemas and temporary names."""

    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise SchemaSafetyError(
            f"unsafe schema name: {name!r}; expected letters/digits/_ starting with a letter"
        )
    if name in _RESERVED or name.startswith("pg_"):
        raise SchemaSafetyError(f"refusing to use reserved schema: {name!r}")
    return name


def create_schema(engine: Engine, schema: str) -> None:
    """Create the schema if it does not exist (idempotent)."""

    validate_schema_name(schema)
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))


def create_tables(engine: Engine) -> None:
    """Create the model tables inside the engine's current schema."""

    Base.metadata.create_all(engine)
