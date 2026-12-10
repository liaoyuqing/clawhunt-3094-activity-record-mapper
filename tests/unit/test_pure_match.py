"""Offline AC3 checks: contact resolution never creates contacts."""

from __future__ import annotations

from dataclasses import dataclass

from app.mapper import NEW_MATCH, resolve_contact
from app.text import match_key, normalize_phone


@dataclass
class FakeContact:
    phone_normalized: str | None
    match_key: str | None
    deleted_at: object | None = None


def test_phone_hit_returns_existing_contact():
    candidate = FakeContact("13800138000", None)
    contact, method = resolve_contact([candidate], "13800138000", "张三", "星澜科技")
    assert contact is candidate
    assert method == "phone"


def test_name_and_company_hit_returns_existing_contact():
    key = match_key("张 三", "星澜科技")
    candidate = FakeContact(None, key)
    contact, method = resolve_contact([candidate], None, " 张 三 ", "星澜科技")
    assert contact is candidate
    assert method == "name_company"


def test_no_match_returns_new_without_creating_contact():
    contact, method = resolve_contact([], normalize_phone("13900139000"), "李四", "云杉数据")
    assert contact is None
    assert method == NEW_MATCH


def test_deleted_candidate_is_ignored():
    candidate = FakeContact("13800138000", None, deleted_at="2026-01-01")
    contact, method = resolve_contact([candidate], "13800138000", "", "")
    assert contact is None
    assert method == NEW_MATCH


def test_phone_precedes_name_company_when_both_exist():
    by_name = FakeContact(None, match_key("张三", "星澜科技"))
    by_phone = FakeContact("13800138000", None)
    contact, method = resolve_contact(
        [by_name, by_phone], "13800138000", "张三", "星澜科技"
    )
    assert contact is by_phone
    assert method == "phone"
