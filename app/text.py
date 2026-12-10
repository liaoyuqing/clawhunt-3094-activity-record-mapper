"""Text normalisation: width folding, traditional-to-simplified, keys."""

from __future__ import annotations

import re
import string
import unicodedata
from datetime import date, time

# Traditional characters that occur in event sheets. The table stays deliberately
# small: an unknown traditional character is kept as-is instead of being guessed.
TRAD_TO_SIMP: dict[str, str] = {
    "會": "会", "員": "员", "專": "专", "屬": "属", "產": "产", "業": "业",
    "級": "级", "與": "与", "談": "谈", "講": "讲", "閉": "闭", "門": "门",
    "訓": "训", "練": "练", "參": "参", "訪": "访", "線": "线", "場": "场",
    "廳": "厅", "館": "馆", "樓": "楼", "層": "层", "區": "区", "間": "间",
    "時": "时", "開": "开", "結": "结", "報": "报", "簽": "签", "狀": "状",
    "態": "态", "備": "备", "註": "注", "說": "说", "數": "数", "據": "据",
    "資": "资", "訊": "讯", "網": "网", "絡": "络", "聯": "联", "繫": "系",
    "電": "电", "話": "话", "號": "号", "機": "机", "營": "营", "運": "运",
    "轉": "转", "趨": "趋", "勢": "势", "創": "创", "價": "价", "鏈": "链",
    "應": "应", "戶": "户", "體": "体", "驗": "验", "務": "务", "團": "团",
    "隊": "队", "項": "项", "計": "计", "劃": "划", "規": "规", "實": "实",
    "階": "阶", "組": "组", "權": "权", "郵": "邮", "碼": "码",
    "認": "认", "證": "证", "讀": "读", "寫": "写", "刪": "删",
    "審": "审", "歷": "历", "匯": "汇", "導": "导",
    "錯": "错", "誤": "误", "統": "统", "標": "标",
    "準": "准", "欄": "栏", "對": "对", "關": "关", "鍵": "键", "紀": "纪",
    "錄": "录", "類": "类", "別": "别", "辦": "办", "點": "点",
    "費": "费", "單": "单", "頁": "页", "圖": "图", "書": "书", "檔": "档",
    "選": "选", "擇": "择", "輸": "输", "總": "总", "額": "额", "預": "预",
    "測": "测", "檢": "检", "視": "视", "廠": "厂", "縣": "县",
    "買": "买", "賣": "卖", "東": "东", "車": "车", "馬": "马", "龍": "龙",
    "華": "华", "萬": "万", "億": "亿", "歲": "岁", "鐘": "钟", "頭": "头",
    "題": "题", "齊": "齐", "歡": "欢", "樂": "乐", "慶": "庆", "賀": "贺",
    "禮": "礼", "廚": "厨", "衛": "卫", "陽": "阳", "陰": "阴",
    "臺": "台", "灣": "湾", "廣": "广", "邊": "边", "際": "际", "內": "内",
    "處": "处", "動": "动", "勞": "劳", "協": "协",
    "質": "质", "貿": "贸", "財": "财", "貨": "货", "貸": "贷", "購": "购",
    "銷": "销", "銀": "银", "錢": "钱", "鐵": "铁", "鋼": "钢", "銅": "铜",
    "軟": "软", "雲": "云", "腦": "脑", "熱": "热", "燈": "灯",
    "問": "问", "聞": "闻", "閱": "阅", "闆": "板", "隨": "随", "險": "险",
    "醫": "医", "藥": "药", "養": "养", "飲": "饮", "雜": "杂", "誌": "志",
    "語": "语", "課": "课", "試": "试", "議": "议", "護": "护", "讓": "让",
    "變": "变", "讚": "赞", "豐": "丰", "負": "负", "責": "责", "則": "则",
    "剛": "刚", "劉": "刘", "劍": "剑", "勵": "励", "勸": "劝", "嚴": "严",
    "圍": "围", "園": "园", "圓": "圆", "聖": "圣", "聲": "声", "職": "职",
    "聽": "听", "肅": "肃", "脅": "胁", "脈": "脉", "腳": "脚", "臉": "脸",
    "臨": "临", "舉": "举", "舊": "旧", "藝": "艺", "蘇": "苏", "虛": "虚",
    "術": "术", "裝": "装", "親": "亲", "覺": "觉", "觀": "观", "觸": "触",
    "訂": "订", "討": "讨", "託": "托", "記": "记", "設": "设", "許": "许",
    "訴": "诉", "診": "诊", "詳": "详", "誠": "诚", "誰": "谁", "調": "调",
    "請": "请", "論": "论", "諮": "咨", "謝": "谢", "識": "识", "譜": "谱",
    "採": "采", "釋": "释", "裡": "里", "麵": "面", "麼": "么", "幾": "几",
    "製": "制", "複": "复", "衝": "冲", "鬥": "斗", "鬆": "松", "佈": "布",
    "佔": "占", "儘": "尽", "兇": "凶", "剋": "克", "盃": "杯", "祕": "秘",
    "菸": "烟", "著": "着", "籤": "签",
}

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
    return "".join(TRAD_TO_SIMP.get(char, char) for char in value)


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
