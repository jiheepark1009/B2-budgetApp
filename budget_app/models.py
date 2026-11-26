"""데이터 모델(dataclass). 파일 I/O나 검증 로직은 여기에 두지 않는다."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

INCOME = "income"
EXPENSE = "expense"
VALID_TYPES = (INCOME, EXPENSE)

DEFAULT_CATEGORIES = ("food", "transport", "rent", "salary", "etc")


@dataclass(frozen=True)
class Transaction:
    """거래 1건. frozen=True 로 불변 객체 -> 수정은 dataclasses.replace 로 새 객체 생성."""

    id: int
    type: str  # income / expense
    date: str  # YYYY-MM-DD
    amount: int  # 양의 정수
    category: str
    memo: str = ""
    tags: tuple[str, ...] = ()
    recurring_id: int | None = None  # 반복 규칙에서 생성된 거래면 규칙 id

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["tags"] = list(self.tags)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transaction":
        return cls(
            id=int(data["id"]),
            type=str(data["type"]),
            date=str(data["date"]),
            amount=int(data["amount"]),
            category=str(data["category"]),
            memo=str(data.get("memo", "")),
            tags=tuple(data.get("tags", [])),
            recurring_id=data.get("recurring_id"),
        )


@dataclass(frozen=True)
class Budget:
    month: str  # YYYY-MM
    amount: int


@dataclass(frozen=True)
class RecurringRule:
    """매월 같은 날 자동 생성되는 거래 규칙 (월급, 월세 등)."""

    id: int
    type: str
    day: int  # 1~31 (짧은 달은 말일로 보정)
    amount: int
    category: str
    memo: str = ""
    tags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["tags"] = list(self.tags)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RecurringRule":
        return cls(
            id=int(data["id"]),
            type=str(data["type"]),
            day=int(data["day"]),
            amount=int(data["amount"]),
            category=str(data["category"]),
            memo=str(data.get("memo", "")),
            tags=tuple(data.get("tags", [])),
        )


@dataclass(frozen=True)
class SearchCriteria:
    """search 조건. 값이 None 이면 해당 조건은 무시."""

    date_from: str | None = None
    date_to: str | None = None
    category: str | None = None
    type: str | None = None
    q: str | None = None
    tag: str | None = None

    def matches(self, tx: Transaction) -> bool:
        if self.date_from and tx.date < self.date_from:
            return False
        if self.date_to and tx.date > self.date_to:
            return False
        if self.category and tx.category != self.category:
            return False
        if self.type and tx.type != self.type:
            return False
        if self.q and self.q.lower() not in tx.memo.lower():
            return False
        if self.tag and self.tag.lower() not in (t.lower() for t in tx.tags):
            return False
        return True


@dataclass
class MonthlySummary:
    month: str
    income: int = 0
    expense: int = 0
    count: int = 0
    by_category: list[tuple[str, int]] = field(default_factory=list)  # 지출 TOP N
    budget: int | None = None

    @property
    def balance(self) -> int:
        return self.income - self.expense

    @property
    def usage_percent(self) -> float | None:
        if self.budget is None or self.budget <= 0:
            return None
        return self.expense / self.budget * 100


@dataclass
class ImportResult:
    imported: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)  # "N번째 줄: 사유"
