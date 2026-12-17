"""Offline checks for app/text.py: keys, names, companies and phones."""

from __future__ import annotations

from datetime import date, time

from app.text import (
    match_key,
    natural_key,
    normalize_company,
    normalize_name,
    normalize_phone,
    normalize_title,
    to_simplified,
)


def test_title_folds_width_traditional_and_punctuation():
    assert normalize_title("會員專屬沙龍：AI 與產業升級") == normalize_title(
        "会员专属沙龙 AI与产业升级"
    )
    assert normalize_title("ＡＩ 沙龙！！") == "ai沙龙"


def test_natural_key_ignores_punctuation_and_tradition_but_not_time():
    day = date(2026, 3, 5)
    assert natural_key("会员专属沙龙：AI 与产业升级", day, time(14, 0)) == natural_key(
        "會員專屬沙龍 AI 與產業升級", day, time(14, 0)
    )
    assert natural_key("沙龙", day, time(14, 0)) != natural_key("沙龙", day, time(15, 0))
    assert natural_key("沙龙", day, time(14, 0)) != natural_key(
        "沙龙", date(2026, 3, 6), time(14, 0)
    )


def test_natural_key_shape():
    key = natural_key("会员社交夜", date(2026, 4, 2), time(19, 0))
    assert key == "会员社交夜|2026-04-02|19:00"


def test_company_suffix_and_width_are_normalised():
    assert normalize_company("星澜科技有限公司") == normalize_company("星澜科技")
    assert normalize_company("星澜科技（上海）有限公司") == "星澜科技上海"
    assert normalize_company("蓝湾资本股份有限公司") == "蓝湾资本"


def test_person_name_folds_spaces_and_case():
    assert normalize_name(" 林 知 夏 ") == "林知夏"
    assert normalize_name("Alice Chen") == "alicechen"


def test_match_key_requires_both_parts():
    assert match_key("蒲月", "青禾设计") == "蒲月|青禾设计"
    assert match_key("蒲月", "") is None
    assert match_key("", "青禾设计") is None


def test_phone_normalisation():
    assert normalize_phone("+86 138-0013-8000") == "13800138000"
    assert normalize_phone("0086 13800138000") == "13800138000"
    assert normalize_phone("138 0013 8000") == "13800138000"
    assert normalize_phone("12345") is None
    assert normalize_phone("") is None
    assert normalize_phone(None) is None


def test_opencc_table_covers_common_traditional_characters():
    assert to_simplified("國發經濟優壇稅") == "国发经济优坛税"
    assert to_simplified("國際論壇：會員專屬沙龍") == "国际论坛：会员专属沙龙"


def test_traditional_title_shares_natural_key_and_all_keys_use_the_table():
    day = date(2026, 12, 17)
    assert normalize_title("國際論壇：國發經濟與優壇稅務") == "国际论坛国发经济与优坛税务"
    assert natural_key("國際論壇：國發經濟與優壇稅務", day, time(9, 0)) == natural_key(
        "国际论坛 国发经济与优坛税务", day, time(9, 0)
    )
    assert natural_key("國際論壇：國發經濟與優壇稅務", day, time(9, 0)) != natural_key(
        "国际论坛 国发经济与优坛税务", day, time(10, 0)
    )
    assert normalize_name("陳 優 壇") == normalize_name("陈 优 坛") == "陈优坛"
    assert normalize_company("國際論壇稅務有限公司") == "国际论坛税务"
    assert (
        match_key("陳優壇", "國際論壇稅務有限公司")
        == match_key("陈优坛", "国际论坛税务有限公司")
        == "陈优坛|国际论坛税务"
    )
