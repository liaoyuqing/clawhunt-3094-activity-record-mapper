"""Text normalisation: width folding, traditional-to-simplified, keys."""

from __future__ import annotations

import re
import string
import unicodedata
from datetime import date, time
from functools import lru_cache

from opencc import OpenCC

# Traditional -> Simplified uses OpenCC's complete dictionaries (config t2s).
# The pure-Python package ships TSPhrases/TSCharacters inside the wheel, so
# conversion is local and needs no network at runtime.


@lru_cache(maxsize=1)
def _t2s() -> OpenCC:
    """Shared OpenCC Traditional-to-Simplified converter (dictionary loaded once)."""

    return OpenCC("t2s")


_CJK_PUNCT = set("，。、；：！？""''（）【】《》〈〉「」『』〔〕…—－~～·•／＼｜＿＋＝＊＆＾％＄＃＠")
_PUNCT = set(string.punctuation) | _CJK_PUNCT

_FULLWIDTH_TABLE = str.maketrans(
    "０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ"
    "ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ：～－（）　",
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz:~-() ",
)

_WS_RE = re.compile(r"\s+")


def to_halfwidth(value: str) -> str:
    """Fold full-width ASCII and ideographic spaces to their half-width forms."""

    text = unicodedata.normalize("NFKC", str(value))
    return text.translate(_FULLWIDTH_TABLE)


def to_simplified(value: str) -> str:
    """Convert Traditional Chinese to Simplified using OpenCC's full table."""

    return _t2s().convert(str(value))


def _fold(value: str) -> str:
    text = to_halfwidth(value)
    text = to_simplified(text)
    text = _WS_RE.sub("", text)
    return text


def normalize_title(value: str) -> str:
    """Normalised title used inside the event natural key.

    Width folding, traditional-to-simplified, punctuation and whitespace removal,
    then case folding. The simplified and traditional spellings of the same event
    therefore end up identical.
    """

    text = _fold(value)
    text = "".join(char for char in text if char not in _PUNCT)
    return text.casefold()


def natural_key(title: str, day: date, starts: time) -> str:
    """Natural key of an event: normalised title + date + start time (HH:MM)."""

    return f"{normalize_title(title)}|{day.isoformat()}|{starts:%H:%M}"


def normalize_name(value: str) -> str:
    """Normalise a person name: no spaces or punctuation, simplified, casefold."""

    text = _fold(value)
    text = "".join(char for char in text if char not in _PUNCT)
    return text.casefold()


def normalize_company(value: str) -> str:
    """Normalise a company name for the name+company match key."""

    text = _fold(value)
    text = "".join(char for char in text if char not in _PUNCT)
    text = re.sub(r"(有限责任公司|股份有限公司|有限公司|公司)$", "", text)
    return text.casefold()


def match_key(name: str, company: str) -> str | None:
    """Return "name|company" when both parts are usable, else None."""

    name_key = normalize_name(name or "")
    company_key = normalize_company(company or "")
    if not name_key or not company_key:
        return None
    return f"{name_key}|{company_key}"


_PHONE_RE = re.compile(r"1[3-9]\d{9}")


def normalize_phone(value: str | None) -> str | None:
    """Strip separators and the +86/0086 prefix; return None if not a mobile."""

    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if not digits:
        return None
    if len(digits) == 13 and digits.startswith("86"):
        digits = digits[2:]
    elif len(digits) == 15 and digits.startswith("0086"):
        digits = digits[4:]
    if _PHONE_RE.fullmatch(digits):
        return digits
    return None
