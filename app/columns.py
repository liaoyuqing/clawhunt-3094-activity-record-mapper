"""Column alias table, header canonicalisation and shape detection."""

from __future__ import annotations

import re

from .enums import BatchShape
from .text import to_halfwidth

# canonical field -> accepted header spellings
ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("活动名称", "活动主题", "主题", "活动标题", "名称"),
    "event_date": ("活动日期", "日期", "举办日期"),
    "time_text": ("时间", "活动时间", "时段", "活动时段"),
    "start_time": ("开始时间", "起始时间"),
    "end_time": ("结束时间", "终止时间"),
    "event_type": ("活动类型", "类型"),
    "format": ("形式", "活动形式", "举办形式"),
    "venue": ("地点", "场地", "活动地点", "会议室"),
    "host_type": ("主办方类型", "主办方", "主办类型"),
    "registered_count": ("报名人数", "报名数", "报名总人数"),
    "attended_count": ("签到人数", "签到数", "实到人数"),
    "attendee_name": ("参与人姓名", "参与人", "姓名", "参会人姓名"),
    "attendee_company": ("参与人企业", "企业", "公司", "单位"),
    "attendee_phone": ("参与人手机", "参与人手机号", "手机号", "手机", "联系电话", "电话"),
    "attendance_status": ("参与状态", "状态", "签到状态"),
    "remark": ("备注", "说明"),
}

_ALIAS_INDEX: dict[str, str] = {
    alias: canonical for canonical, aliases in ALIASES.items() for alias in aliases
}


def _clean_header(raw: str) -> str:
    text = to_halfwidth(str(raw or "")).replace("\ufeff", "")
    text = re.sub(r"[（(][^）)]*[）)]", "", text)
    text = re.sub(r"[\s:：*]+", "", text)
    return text.strip()


def canonicalize(headers: list[str]) -> dict[str, int]:
    """Map canonical field names to column indexes; unknown headers are ignored."""

    mapping: dict[str, int] = {}
    for index, header in enumerate(headers):
        canonical = _ALIAS_INDEX.get(_clean_header(header))
        if canonical is not None and canonical not in mapping:
            mapping[canonical] = index
    return mapping


def detect_shape(headers: list[str]) -> tuple[BatchShape, bool]:
    """Return (shape, assumed).

    Rule from the ticket: the presence of an attendee-name or attendee-phone
    column means attendee_level; otherwise a registered/attended count column
    means event_level. With neither, assume event_level and report SHAPE_ASSUMED.
    """

    mapping = canonicalize(headers)
    if "attendee_name" in mapping or "attendee_phone" in mapping:
        return BatchShape.ATTENDEE_LEVEL, False
    if "registered_count" in mapping or "attended_count" in mapping:
        return BatchShape.EVENT_LEVEL, False
    return BatchShape.EVENT_LEVEL, True
