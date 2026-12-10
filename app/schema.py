"""One-off schema helpers used by the tests and the evidence scripts.

Safety rules:
- a schema name must match ^import3094_[0-9a-f]{8}$;
- only schemas created by this process are dropped;
- before DROP we verify that pg_namespace says the owner is the current user;
- before DROP we also refuse when objects in other schemas depend on objects in
  this schema (foreign keys, views, ...), because DROP ... CASCADE would delete
  those external objects as well.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .models import Base

SCHEMA_RE = re.compile(r"^import3094_[0-9a-f]{8}$")
_OWNED: set[str] = set()


class SchemaSafetyError(RuntimeError):
    """Raised when a schema is unsafe to create or drop."""


@dataclass(frozen=True)
class ExternalDependency:
    """One object outside the schema that depends on an object inside it."""

    dependent_schema: str
    dependent_relation: str
    referenced_relation: str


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


def external_dependents(engine: Engine, schema: str) -> list[ExternalDependency]:
    """Return external objects that depend on objects inside the schema.

    DROP SCHEMA ... CASCADE removes dependent objects even when they live in
    another schema (a foreign key from another schema, a view, ...).  This
    helper walks pg_depend and resolves both sides to relations, covering:

    * relation-level dependencies (views/matviews/sequences -> table);
    * foreign-key constraints (pg_constraint -> referenced table index).

    The target schema itself is validated first; rows are returned in a stable
    order so callers can print them in error messages.
    """

    validate_schema_name(schema)
    query = text(
        """
        WITH edges AS (
            SELECT d.objid AS dependent_oid, d.refobjid AS referenced_oid
            FROM pg_depend d
            WHERE d.classid = 'pg_class'::regclass
              AND d.refclassid = 'pg_class'::regclass
            UNION
            SELECT con.conrelid AS dependent_oid, idx.indrelid AS referenced_oid
            FROM pg_depend d
            JOIN pg_constraint con ON con.oid = d.objid
            JOIN pg_index idx ON idx.indexrelid = d.refobjid
            WHERE d.classid = 'pg_constraint'::regclass
              AND d.refclassid = 'pg_class'::regclass
              AND con.contype = 'f'
        )
        SELECT DISTINCT dep_ns.nspname AS dependent_schema,
                        dep_cls.relname AS dependent_relation,
                        ref_cls.relname AS referenced_relation
        FROM edges e
        JOIN pg_class dep_cls ON dep_cls.oid = e.dependent_oid
        JOIN pg_namespace dep_ns ON dep_ns.oid = dep_cls.relnamespace
        JOIN pg_class ref_cls ON ref_cls.oid = e.referenced_oid
        JOIN pg_namespace ref_ns ON ref_ns.oid = ref_cls.relnamespace
        WHERE ref_ns.nspname = :schema
          AND dep_ns.nspname <> :schema
          AND dep_ns.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
          AND dep_ns.nspname NOT LIKE 'pg_temp%'
          AND dep_ns.nspname NOT LIKE 'pg_toast_temp%'
        ORDER BY dependent_schema, dependent_relation, referenced_relation
        """
    )
    with engine.connect() as connection:
        rows = connection.execute(query, {"schema": schema}).all()
    return [
        ExternalDependency(
            dependent_schema=row[0],
            dependent_relation=row[1],
            referenced_relation=row[2],
        )
        for row in rows
    ]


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
    dependents = external_dependents(engine, schema)
    if dependents:
        details = ", ".join(
            f"{d.dependent_schema}.{d.dependent_relation}->{d.referenced_relation}"
            for d in dependents
        )
        raise SchemaSafetyError(
            f"refusing to drop {schema!r}: external dependents exist ({details})"
        )
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    _OWNED.discard(schema)


def create_tables(engine: Engine) -> None:
    Base.metadata.create_all(engine)
