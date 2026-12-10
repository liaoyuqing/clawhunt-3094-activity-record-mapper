"""Offline checks for the schema-name guard (no connection is opened)."""

from __future__ import annotations

import re

import pytest

from app.schema import SCHEMA_RE, SchemaSafetyError, new_schema_name, validate_schema_name


@pytest.mark.parametrize(
    "name",
    ["import3094_deadbeef", "import3094_00000000", "import3094_9f3a1c2d"],
)
def test_valid_schema_names(name):
    assert validate_schema_name(name) == name
    assert SCHEMA_RE.fullmatch(name)


@pytest.mark.parametrize(
    "name",
    [
        "public",
        "import3094_test_abcd1234",
        "import3094_DEADBEEF",
        "import3094_deadbee",
        "import3094_deadbeef00",
        "import3094_deadbeef; DROP SCHEMA public",
        "",
    ],
)
def test_invalid_schema_names(name):
    with pytest.raises(SchemaSafetyError):
        validate_schema_name(name)


def test_new_schema_name_matches_the_guard_and_is_unique():
    first = new_schema_name()
    second = new_schema_name()
    assert re.fullmatch(r"import3094_[0-9a-f]{8}", first)
    assert first != second
