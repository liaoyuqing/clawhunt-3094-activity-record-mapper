"""Date parsing for the event date column."""

from __future__ import annotations

import re
from datetime import date

from .text import to_halfwidth


class DateParseError(ValueError):
    """Raised when an event date cell is not a recognisable calendar date."""


_PATTERNS = (
    re.compile(r"^(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})$"),
    re.compile(r"^(?P<y>\d{4})/(?P<m>\d{1,2})/(?P<d>\d{1,2})$"),
    re.compile(r"^(?P<y>\d{4})\.(?P<m>\d{1,2})\.(?P<d>\d{1,2})$"),
    re.compile(r"^(?P<y>\d{4})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日?$"),
)

_COMPACT = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})(?P<d>\d{2})$")


def parse_event_date(raw: str | None) -> date:
    """Parse the date spellings used by the source sheets.

    Accepts 2026-03-05, 2026/3/5, 2026.3.5, 2026年3月5日 and 20260305.
    """

    if raw is None or not str(raw).strip():
        raise DateParseError("empty date value")
    text = re.sub(r"\s+", "", to_halfwidth(str(raw)))
    for pattern in _PATTERNS:
        match = pattern.match(text)
        if match:
            try:
                return date(int(match.group("y")), int(match.group("m")), int(match.group("d")))
            except ValueError as exc:
                raise DateParseError(f"invalid calendar date: {raw!r}") from exc
    compact = _COMPACT.match(text)
    if compact:
        try:
            return date(
                int(compact.group("y")),
                int(compact.group("m")),
                int(compact.group("d")),
            )
        except ValueError as exc:
            raise DateParseError(f"invalid calendar date: {raw!r}") from exc
    raise DateParseError(f"unsupported date expression: {raw!r}")
