"""One-off schema helpers used by the tests and the evidence scripts.

Safety rules:
- a schema name must match ^import3094_[0-9a-f]{8}$;
- only schemas created by this process are dropped;
- before DROP we verify that pg_namespace says the owner is the current user.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .models import Base

SCHEMA_RE = re.compile(r"^import3094_[0-9a-f]{8}$")
_OWNED: set[str] = set()


class SchemaSafetyError(RuntimeError):
    """Raised when a schema is unsafe to create or drop."""


def validate_schema_name(name: str) -> str:
    if not isinstance(name, str) or not SCHEMA_RE.fullmatch(name):
        raise SchemaSafetyError(
            f"unsafe schema name: {name!r}; expected import3094_<8 hex chars>"
        )
    return name


def new_schema_name() -> str:
    return "import3094_" + uuid.uuid4().hex[:8]


def create_schema(engine: Engine, schema: str) -> None:
    validate_schema_name(schema)
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    _OWNED.add(schema)


def schema_owner(engine: Engine, schema: str) -> str | None:
    with engine.connect() as connection:
        return connection.scalar(
            text(
                "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = :name"
            ),
            {"name": schema},
        )


def drop_schema(engine: Engine, schema: str) -> None:
    validate_schema_name(schema)
    if schema not in _OWNED:
        raise SchemaSafetyError(
            f"refusing to drop {schema!r}: not created by this process"
        )
    owner = schema_owner(engine, schema)
    if owner is None:
        _OWNED.discard(schema)
        return
    with engine.connect() as connection:
        current = connection.scalar(text("SELECT current_user"))
    if owner != current:
        raise SchemaSafetyError(
            f"refusing to drop {schema!r}: owned by {owner!r}, not current_user"
        )
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    _OWNED.discard(schema)


def create_tables(engine: Engine) -> None:
    Base.metadata.create_all(engine)
