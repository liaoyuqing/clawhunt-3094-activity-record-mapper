"""Offline checks for the schema-name guard (no connection is opened)."""

from __future__ import annotations

import pytest

from app.schema import SchemaSafetyError, validate_schema_name


@pytest.mark.parametrize("name", ["import3094_verify", "tenant_3094", "a", "A_1"])
def test_valid_schema_names(name):
    assert validate_schema_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        "1starts_with_digit",
        "has space",
        "bad-name",
        "public",
        "pg_catalog",
        "pg_temp_1",
        "x" * 64,
    ],
)
def test_invalid_schema_names(name):
    with pytest.raises(SchemaSafetyError):
        validate_schema_name(name)
