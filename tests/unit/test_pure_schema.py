"""Offline checks for the schema-name/prefix guard (no connection is opened)."""

from __future__ import annotations

import re

import pytest

import app.schema as schema
from app.schema import (
    SCHEMA_PREFIX,
    SCHEMA_RE,
    SchemaSafetyError,
    new_schema_name,
    validate_schema_name,
    validate_schema_prefix,
)


@pytest.mark.parametrize("suffix", ["deadbeef", "00000000", "9f3a1c2d"])
def test_valid_schema_names(suffix):
    name = SCHEMA_PREFIX + suffix
    assert validate_schema_name(name) == name
    assert SCHEMA_RE.fullmatch(name)


@pytest.mark.parametrize(
    "name",
    [
        "public",
        SCHEMA_PREFIX + "test_abcd1234",
        SCHEMA_PREFIX + "DEADBEEF",
        SCHEMA_PREFIX + "deadbee",
        SCHEMA_PREFIX + "deadbeef00",
        SCHEMA_PREFIX + "deadbeef; DROP SCHEMA public",
        "",
    ],
)
def test_invalid_schema_names(name):
    with pytest.raises(SchemaSafetyError):
        validate_schema_name(name)


def test_new_schema_name_matches_the_guard_and_is_unique():
    first = new_schema_name()
    second = new_schema_name()
    assert first.startswith(SCHEMA_PREFIX)
    assert re.fullmatch(re.escape(SCHEMA_PREFIX) + r"[0-9a-f]{8}", first)
    assert first != second


def test_a_foreign_prefix_is_rejected(monkeypatch):
    monkeypatch.setattr(schema, "SCHEMA_PREFIX", "probe3094_")
    monkeypatch.setattr(
        schema, "SCHEMA_RE", re.compile(r"^probe3094_[0-9a-f]{8}$")
    )
    assert schema.new_schema_name().startswith("probe3094_")
    assert validate_schema_name("probe3094_deadbeef") == "probe3094_deadbeef"
    with pytest.raises(SchemaSafetyError):
        validate_schema_name("import3094_deadbeef")


@pytest.mark.parametrize(
    "prefix", ["", "bad-prefix", "1starts_with_digit", "has space", "x" * 42]
)
def test_invalid_prefix_is_rejected(prefix):
    with pytest.raises(SchemaSafetyError):
        validate_schema_prefix(prefix)
