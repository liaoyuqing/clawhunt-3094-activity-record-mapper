"""Parse the wall-clock time spellings found in event sheets.

Supported shapes::

    14:00-16:00      14：00～16：00      9:30~11:00
    下午2点到4点      晚上7点到9点       上午9点-11点半
    全天             全天（09:00-18:00）

The result is always a pair of local times plus an all_day flag.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import time

from .text import to_halfwidth

DEFAULT_DURATION_MINUTES = 120
ALL_DAY_START = time(9, 0)
ALL_DAY_END = time(18, 0)

_PM_PREFIXES = ("下午", "晚上", "傍晚", "晚")
_AM_PREFIXES = ("上午", "早上", "清晨", "凌晨")
_NOON_PREFIXES = ("中午",)
_PREFIXES = _PM_PREFIXES + _AM_PREFIXES + _NOON_PREFIXES

_CN_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


class TimeParseError(ValueError):
    """Raised when a time cell cannot be turned into a valid window."""

    code = "TIME_RANGE_INVALID"


@dataclass(frozen=True)
class TimeWindow:
    starts: time
    ends: time
    all_day: bool
    inferred_end: bool = False


def _cn_number(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    if token == "十":
        return 10
    if token.startswith("十"):
        rest = token[1:]
        return 10 + _CN_DIGITS[rest] if rest in _CN_DIGITS else None
    if token.endswith("十"):
        head = token[:-1]
        return _CN_DIGITS[head] * 10 if head in _CN_DIGITS else None
    if len(token) == 2 and "十" in token:
        head, rest = token.split("十", 1)
        if head in _CN_DIGITS and rest in _CN_DIGITS:
            return _CN_DIGITS[head] * 10 + _CN_DIGITS[rest]
    if token in _CN_DIGITS:
        return _CN_DIGITS[token]
    return None


def _apply_prefix(hour: int, prefix: str | None) -> int:
    if prefix in _PM_PREFIXES:
        if hour == 12:
            return 12
        return hour + 12 if hour < 12 else hour
    if prefix in _NOON_PREFIXES:
        if hour == 12:
            return 12
        return hour + 12 if hour < 12 else hour
    if prefix in _AM_PREFIXES and hour == 12:
        return 0
    return hour


def _minutes(token: str | None) -> int:
    if not token:
        return 0
    if token == "半":
        return 30
    digits = re.sub(r"\D", "", token)
    return int(digits) if digits else 0


def _validate(starts: time, ends: time, *, all_day: bool, inferred_end: bool) -> TimeWindow:
    if ends <= starts:
        raise TimeParseError(f"end {ends:%H:%M} is not after start {starts:%H:%M}")
    return TimeWindow(starts=starts, ends=ends, all_day=all_day, inferred_end=inferred_end)


_RANGE_RE = re.compile(
    r"^(?P<h1>\d{1,2})(?::|点|时)(?P<m1>\d{1,2})?\s*(?:-|~|至|到|—|–)\s*"
    r"(?P<h2>\d{1,2})(?::|点|时)(?P<m2>\d{1,2})?$"
)

_NATURAL_RE = re.compile(
    r"^(?P<p1>上午|下午|晚上|傍晚|晚|早上|清晨|凌晨|中午)?\s*"
    r"(?P<h1>[0-9]{1,2}|[零一二三四五六七八九十两]{1,3})\s*[点时]\s*"
    r"(?P<m1>半|[0-9]{1,2}\s*分?)?\s*(?:-|~|至|到|—|–)\s*"
    r"(?P<p2>上午|下午|晚上|傍晚|晚|早上|清晨|凌晨|中午)?\s*"
    r"(?P<h2>[0-9]{1,2}|[零一二三四五六七八九十两]{1,3})\s*[点时]\s*"
    r"(?P<m2>半|[0-9]{1,2}\s*分?)?$"
)

_SINGLE_RE = re.compile(
    r"^(?P<p>上午|下午|晚上|傍晚|晚|早上|清晨|凌晨|中午)?\s*"
    r"(?P<h>[0-9]{1,2}|[零一二三四五六七八九十两]{1,3})\s*"
    r"(?::|点|时)\s*(?P<m>半|[0-9]{1,2}\s*分?)?$"
)


def _strip_spaces(text: str) -> str:
    return re.sub(r"\s+", "", text)


def parse_time_window(
    raw: str | None, *, default_duration_minutes: int = DEFAULT_DURATION_MINUTES
) -> TimeWindow:
    """Parse one time cell; raise TimeParseError when it is not usable."""

    if raw is None or not str(raw).strip():
        raise TimeParseError("empty time value")
    text = _strip_spaces(to_halfwidth(str(raw)))
    text = text.replace("時", "时").replace("點", "点").replace("—", "-").replace("–", "-")

    all_day_marker = "全天" in text or text in {"整日", "整天"}
    probe = text.replace("全天", "")
    probe = re.sub(r"[（(][^）)]*[）)]", "", probe)

    if probe:
        return _parse_explicit(probe)
    if all_day_marker:
        return TimeWindow(starts=ALL_DAY_START, ends=ALL_DAY_END, all_day=True)
    raise TimeParseError(f"unsupported time expression: {raw!r}")


def _parse_explicit(probe: str) -> TimeWindow:
    normalised = probe.replace("：", ":")

    match = _RANGE_RE.match(normalised)
    if match:
        hour1 = int(match.group("h1"))
        minute1 = int(match.group("m1") or 0)
        hour2 = int(match.group("h2"))
        minute2 = int(match.group("m2") or 0)
        return _validate(
            _clock(hour1, minute1),
            _clock(hour2, minute2),
            all_day=False,
            inferred_end=False,
        )

    natural = _NATURAL_RE.match(normalised)
    if natural:
        return _natural_window(natural)

    single = _SINGLE_RE.match(normalised)
    if single:
        window = _single_window(single)
        return TimeWindow(
            starts=window.starts,
            ends=window.ends,
            all_day=False,
            inferred_end=True,
        )

    raise TimeParseError(f"unsupported time expression: {probe!r}")


def _clock(hour: int, minute: int) -> time:
    if not 0 <= hour <= 23:
        raise TimeParseError(f"hour out of range: {hour}")
    if not 0 <= minute <= 59:
        raise TimeParseError(f"minute out of range: {minute}")
    return time(hour, minute)


def _natural_window(match: re.Match[str]) -> TimeWindow:
    p1 = match.group("p1")
    p2 = match.group("p2")
    hour1 = _cn_number(match.group("h1"))
    hour2 = _cn_number(match.group("h2"))
    if hour1 is None or hour2 is None:
        raise TimeParseError("unreadable hour")
    minute1 = _minutes(match.group("m1"))
    minute2 = _minutes(match.group("m2"))

    start_hour = _apply_prefix(hour1, p1)
    if p2 is None and p1 in _PM_PREFIXES and hour2 < 12:
        end_hour = hour2 + 12
    elif p2 is None and p1 in _NOON_PREFIXES and hour2 < 12:
        end_hour = hour2 + 12
    else:
        end_hour = _apply_prefix(hour2, p2)

    return _validate(
        _clock(start_hour, minute1),
        _clock(end_hour, minute2),
        all_day=False,
        inferred_end=False,
    )


def _single_window(match: re.Match[str]) -> TimeWindow:
    hour = _cn_number(match.group("h"))
    if hour is None:
        raise TimeParseError("unreadable hour")
    minute = _minutes(match.group("m"))
    start = _clock(_apply_prefix(hour, match.group("p")), minute)
    total = start.hour * 60 + start.minute + DEFAULT_DURATION_MINUTES
    end = time((total // 60) % 24, total % 60)
    return _validate(start, end, all_day=False, inferred_end=True)
