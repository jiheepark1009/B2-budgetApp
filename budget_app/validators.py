"""문자열 입력 -> 검증된 타입으로 바꾸는 순수 함수 모음.

CLI(대화형 입력, 옵션 인자)와 CSV import 가 같은 검증 규칙을 공유한다.
"""

from __future__ import annotations

import calendar
import re
from datetime import datetime

from .errors import ValidationError
from .models import VALID_TYPES

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_MONTH_RE = re.compile(r"\d{4}-\d{2}")


def parse_date(text: str) -> str:
    text = text.strip()
    if not _DATE_RE.fullmatch(text):
        raise ValidationError(
            f"날짜 형식이 올바르지 않습니다: '{text}'",
            "YYYY-MM-DD 형식으로 입력하세요 (예: 2026-11-27)",
        )
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValidationError(
            f"존재하지 않는 날짜입니다: '{text}'", "달력에 있는 날짜인지 확인하세요."
        ) from None
    return text


def parse_month(text: str) -> str:
    text = text.strip()
    if not _MONTH_RE.fullmatch(text) or not 1 <= int(text[5:]) <= 12:
        raise ValidationError(
            f"월 형식이 올바르지 않습니다: '{text}'",
            "YYYY-MM 형식으로 입력하세요 (예: 2026-11)",
        )
    return text


def month_range(month: str) -> tuple[str, str]:
    """'2026-02' -> ('2026-02-01', '2026-02-28')"""
    year, mon = int(month[:4]), int(month[5:])
    last_day = calendar.monthrange(year, mon)[1]
    return f"{month}-01", f"{month}-{last_day:02d}"


def parse_amount(text: str) -> int:
    cleaned = text.strip().replace(",", "")
    if not cleaned.isdigit() or int(cleaned) <= 0:
        raise ValidationError(
            f"금액은 1 이상의 정수여야 합니다: '{text.strip()}'",
            "숫자만 입력하세요 (예: 12000). 0, 음수, 소수는 사용할 수 없습니다.",
        )
    return int(cleaned)


def parse_type(text: str) -> str:
    value = text.strip().lower()
    if value not in VALID_TYPES:
        raise ValidationError(
            f"type 은 income 또는 expense 만 가능합니다: '{text.strip()}'",
            "income(수입) / expense(지출) 중 하나를 입력하세요.",
        )
    return value


def parse_category_name(text: str) -> str:
    name = text.strip().lower()
    if not name:
        raise ValidationError("카테고리 이름이 비어 있습니다.", "예: food, transport")
    if "," in name or len(name) > 30:
        raise ValidationError(
            f"사용할 수 없는 카테고리 이름입니다: '{name}'",
            "쉼표를 빼고 30자 이내로 입력하세요.",
        )
    return name


def parse_tags(text: str) -> tuple[str, ...]:
    """'a, b,a' -> ('a', 'b')  (공백 제거, 빈 값/중복 제거, 순서 유지)"""
    seen: dict[str, None] = {}
    for part in text.split(","):
        part = part.strip()
        if part:
            seen.setdefault(part, None)
    return tuple(seen)


def parse_id(text: str) -> int:
    cleaned = text.strip()
    if not cleaned.isdigit() or int(cleaned) <= 0:
        raise ValidationError(
            f"id 는 1 이상의 정수여야 합니다: '{cleaned}'", "list 로 id 를 확인하세요."
        )
    return int(cleaned)


def parse_limit(text: str) -> int:
    cleaned = text.strip()
    if not cleaned.isdigit():
        raise ValidationError(
            f"--limit 은 0 이상의 정수여야 합니다: '{cleaned}'", "0 은 '전체'를 뜻합니다."
        )
    return int(cleaned)


def parse_day(text: str) -> int:
    cleaned = text.strip()
    if not cleaned.isdigit() or not 1 <= int(cleaned) <= 31:
        raise ValidationError(
            f"일(day)은 1~31 사이 정수여야 합니다: '{cleaned}'",
            "31일 규칙은 짧은 달에 말일로 자동 보정됩니다.",
        )
    return int(cleaned)
