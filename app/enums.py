"""Enumerations and lookup tables shared by the mapper."""

from __future__ import annotations

from enum import Enum


class BatchShape(str, Enum):
    """Physical shape of an event-record sheet."""

    EVENT_LEVEL = "event_level"
    ATTENDEE_LEVEL = "attendee_level"


class SourceType(str, Enum):
    EVENT_RECORD = "event_record"
    MEMBER_ROSTER = "member_roster"


class BatchStatus(str, Enum):
    RUNNING = "running"
    COMMITTED = "committed"
    FAILED = "failed"


class AttendanceStatus(str, Enum):
    ATTENDED = "attended"
    REGISTERED = "registered"
    ABSENT = "absent"
    CANCELLED = "cancelled"


STATUS_PRIORITY: dict[str, int] = {
    AttendanceStatus.ATTENDED.value: 3,
    AttendanceStatus.REGISTERED.value: 2,
    AttendanceStatus.ABSENT.value: 1,
    AttendanceStatus.CANCELLED.value: 0,
}

STATUS_ALIASES: dict[str, str] = {
    "已签到": AttendanceStatus.ATTENDED.value,
    "签到": AttendanceStatus.ATTENDED.value,
    "已参加": AttendanceStatus.ATTENDED.value,
    "出席": AttendanceStatus.ATTENDED.value,
    "已报名": AttendanceStatus.REGISTERED.value,
    "报名": AttendanceStatus.REGISTERED.value,
    "待签到": AttendanceStatus.REGISTERED.value,
    "缺席": AttendanceStatus.ABSENT.value,
    "未到": AttendanceStatus.ABSENT.value,
    "爽约": AttendanceStatus.ABSENT.value,
    "取消": AttendanceStatus.CANCELLED.value,
    "已取消": AttendanceStatus.CANCELLED.value,
}

EVENT_TYPE_ALIASES: dict[str, str] = {
    "沙龙": "salon",
    "讲座": "lecture",
    "路演": "roadshow",
    "闭门会": "closed_door",
    "社交": "social",
    "培训": "training",
    "参访": "visit",
}

FORMAT_ALIASES: dict[str, str] = {
    "线下": "offline",
    "线上": "online",
    "线上线下": "hybrid",
    "线上+线下": "hybrid",
    "混合": "hybrid",
}

HOST_TYPE_ALIASES: dict[str, str] = {
    "空间自办": "self",
    "会员企业主办": "member",
    "合作方主办": "partner",
}


class MatchMethod(str, Enum):
    PHONE = "phone"
    NAME_COMPANY = "name_company"
    GUEST = "guest"


class IssueCode(str, Enum):
    """Stable problem codes, also documented in README."""

    SHAPE_ASSUMED = "SHAPE_ASSUMED"
    ATTENDEE_UNMATCHED = "ATTENDEE_UNMATCHED"
    COUNT_MISMATCH = "COUNT_MISMATCH"
    TIME_RANGE_INVALID = "TIME_RANGE_INVALID"
    TIME_END_INFERRED = "TIME_END_INFERRED"
    REQUIRED_FIELD_MISSING = "REQUIRED_FIELD_MISSING"
    ENUM_UNKNOWN = "ENUM_UNKNOWN"
    DATE_INVALID = "DATE_INVALID"
    COUNT_INVALID = "COUNT_INVALID"
    STATUS_UNKNOWN = "STATUS_UNKNOWN"
    ROSTER_BATCH_MISSING = "ROSTER_BATCH_MISSING"


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
