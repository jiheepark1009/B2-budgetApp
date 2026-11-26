"""출력 포맷터: 외부 라이브러리 없이 한글(전각 2칸) 폭을 고려한 표 정렬."""

from __future__ import annotations

import unicodedata
from typing import Sequence

from .models import MonthlySummary, Transaction


def display_width(text: str) -> int:
    """터미널에서 차지하는 칸 수 (한글/전각=2, 나머지=1)."""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def truncate(text: str, max_width: int) -> str:
    if display_width(text) <= max_width:
        return text
    out, width = "", 0
    for ch in text:
        w = display_width(ch)
        if width + w > max_width - 1:
            break
        out += ch
        width += w
    return out + "…"


def pad(text: str, width: int, align: str = "left") -> str:
    gap = max(width - display_width(text), 0)
    return " " * gap + text if align == "right" else text + " " * gap


def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    aligns: Sequence[str] | None = None,
) -> str:
    aligns = aligns or ["left"] * len(headers)
    widths = [
        max(display_width(h), *(display_width(r[i]) for r in rows)) if rows else display_width(h)
        for i, h in enumerate(headers)
    ]
    sep = "-+-".join("-" * w for w in widths)
    lines = [" | ".join(pad(h, widths[i], aligns[i]) for i, h in enumerate(headers)).rstrip(), sep]
    for row in rows:
        lines.append(" | ".join(pad(c, widths[i], aligns[i]) for i, c in enumerate(row)).rstrip())
    return "\n".join(lines)


def money(value: int) -> str:
    return f"{value:,}원"


def format_transactions(transactions: Sequence[Transaction]) -> str:
    rows = [
        [
            str(t.id),
            t.date,
            t.type,
            t.category,
            f"{t.amount:,}",
            truncate(t.memo, 24),
            ",".join(t.tags),
        ]
        for t in transactions
    ]
    headers = ["ID", "날짜", "구분", "카테고리", "금액", "메모", "태그"]
    aligns = ["right", "left", "left", "left", "right", "left", "left"]
    return render_table(headers, rows, aligns)


def format_summary(s: MonthlySummary) -> str:
    if s.count == 0:
        lines = [f"=== {s.month} 월별 요약 ===", "데이터 없음: 해당 월에 등록된 거래가 없습니다."]
        if s.budget is not None:
            lines.append(f"[예산] {money(s.budget)} (사용 0원, 0.0%)")
        return "\n".join(lines)

    lines = [
        f"=== {s.month} 월별 요약 ===",
        f"총 수입 : {money(s.income):>16}",
        f"총 지출 : {money(s.expense):>16}",
        f"잔  액  : {money(s.balance):>16}",
        f"거래 건수: {s.count}건",
        "",
        f"[카테고리별 지출 TOP {len(s.by_category)}]",
    ]
    if s.by_category:
        rows = [
            [str(i), name, f"{amount:,}", f"{amount / s.expense * 100:.1f}%"]
            for i, (name, amount) in enumerate(s.by_category, start=1)
        ]
        lines.append(render_table(["순위", "카테고리", "지출(원)", "비중"], rows, ["right", "left", "right", "right"]))
    else:
        lines.append("지출 내역이 없습니다.")

    lines.append("")
    if s.budget is None:
        lines.append("[예산] 설정되지 않음 (budget set --month {} --amount <금액>)".format(s.month))
    else:
        pct = s.usage_percent or 0.0
        filled = min(int(pct / 5), 20)
        bar = "█" * filled + "░" * (20 - filled)
        lines.append(f"[예산] {money(s.budget)} 중 {money(s.expense)} 사용")
        lines.append(f"       {bar} {pct:.1f}%")
        if s.expense > s.budget:
            lines.append(f"       🚨 경고: 예산을 {money(s.expense - s.budget)} 초과했습니다!")
        elif pct >= 80:
            lines.append(f"       ⚠ 주의: 예산의 80% 이상을 사용했습니다. (남은 예산 {money(s.budget - s.expense)})")
        else:
            lines.append(f"       남은 예산 {money(s.budget - s.expense)}")
    return "\n".join(lines)
