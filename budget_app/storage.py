"""저장소 계층: JSONL 파일 I/O 만 담당한다. 비즈니스 규칙(검증/요약)은 모르는 계층.

핵심 설계
- 읽기  : iter_records() 가 제너레이터 -> 한 줄씩 읽어 yield (전체 로드 X)
- 추가  : append (끝에 한 줄 추가 + fsync)
- 수정/삭제: rewrite() = 임시 파일에 스트리밍으로 새로 쓰고 -> os.replace 로 원자적 교체
             (쓰는 도중 죽어도 원본 파일은 그대로 남는다)
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .errors import ConflictError, NotFoundError, StorageError
from .models import (
    DEFAULT_CATEGORIES,
    Budget,
    RecurringRule,
    Transaction,
)

Record = dict[str, Any]


class JsonlFile:
    """JSONL(한 줄 = JSON 객체 1개) 파일 1개를 다루는 저수준 헬퍼."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def ensure(self) -> bool:
        """파일이 없으면 만들고 True(새로 만듦) 반환."""
        if self.path.exists():
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch()
        return True

    def iter_records(self) -> Iterator[Record]:
        """[제너레이터] 한 줄씩 파싱해 yield. 손상된 줄은 줄 번호와 함께 오류."""
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise StorageError(
                        f"{self.path.name} 의 {lineno}번째 줄이 손상되었습니다 ({exc.msg}).",
                        f"해당 줄을 수정/삭제하거나 backup 파일로 복구하세요: {self.path}",
                    ) from exc
                if not isinstance(record, dict):
                    raise StorageError(
                        f"{self.path.name} 의 {lineno}번째 줄이 JSON 객체가 아닙니다.",
                        f"파일을 확인하세요: {self.path}",
                    )
                yield record

    def append_many(self, records: Iterable[Record]) -> int:
        """레코드를 파일 끝에 추가하고 추가 건수를 반환."""
        count = 0
        needs_newline = self._lacks_trailing_newline()
        with self.path.open("a", encoding="utf-8", newline="\n") as fh:
            if needs_newline:  # 이전에 비정상 종료로 개행 없이 끝난 경우 줄이 붙지 않게 보호
                fh.write("\n")
            for record in records:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                count += 1
            fh.flush()
            os.fsync(fh.fileno())
        return count

    def append(self, record: Record) -> None:
        self.append_many([record])

    def rewrite(self, transform: Callable[[Record], Record | None]) -> int:
        """스트리밍 재작성. transform 이 같은 객체를 돌려주면 유지, 새 dict 면 수정, None 이면 삭제.

        변경 건수를 반환하며, 변경이 0건이면 원본 파일을 건드리지 않는다.
        """
        fd, tmp_name = tempfile.mkstemp(
            dir=self.path.parent, prefix=self.path.name + ".", suffix=".tmp"
        )
        changed = 0
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
                for record in self.iter_records():
                    new = transform(record)
                    if new is not record:
                        changed += 1
                    if new is not None:
                        out.write(json.dumps(new, ensure_ascii=False) + "\n")
                out.flush()
                os.fsync(out.fileno())
            if changed:
                os.replace(tmp_name, self.path)  # 원자적 교체
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return changed

    def _lacks_trailing_newline(self) -> bool:
        try:
            if self.path.stat().st_size == 0:
                return False
            with self.path.open("rb") as fh:
                fh.seek(-1, os.SEEK_END)
                return fh.read(1) != b"\n"
        except FileNotFoundError:
            return False


def _convert(factory: Callable[[Record], Any], record: Record, source: str) -> Any:
    try:
        return factory(record)
    except (KeyError, TypeError, ValueError) as exc:
        raise StorageError(
            f"{source} 에 필수 필드가 없거나 형식이 잘못된 데이터가 있습니다 ({exc!r}).",
            "파일을 직접 수정했다면 되돌리거나 backup 파일로 복구하세요.",
        ) from exc


class TransactionRepository:
    """transactions.jsonl 전담. 거래 도메인 객체 <-> 파일 레코드 변환."""

    def __init__(self, path: Path) -> None:
        self._file = JsonlFile(path)

    @property
    def path(self) -> Path:
        return self._file.path

    def ensure(self) -> bool:
        return self._file.ensure()

    def iter_all(self) -> Iterator[Transaction]:
        """[제너레이터] 거래를 하나씩 yield."""
        for record in self._file.iter_records():
            yield _convert(Transaction.from_dict, record, self._file.path.name)

    def next_id(self) -> int:
        return max((r.get("id", 0) for r in self._file.iter_records()), default=0) + 1

    def append_many(self, transactions: Iterable[Transaction]) -> int:
        return self._file.append_many(t.to_dict() for t in transactions)

    def get(self, tx_id: int) -> Transaction | None:
        return next((t for t in self.iter_all() if t.id == tx_id), None)

    def update(self, tx_id: int, **changes: Any) -> Transaction:
        updated: Transaction | None = None

        def transform(record: Record) -> Record | None:
            nonlocal updated
            if record.get("id") != tx_id:
                return record
            updated = replace(_convert(Transaction.from_dict, record, self.path.name), **changes)
            return updated.to_dict()

        self._file.rewrite(transform)
        if updated is None:
            raise NotFoundError(f"id {tx_id} 인 거래가 없습니다.", "list 로 존재하는 id 를 확인하세요.")
        return updated

    def delete(self, tx_id: int) -> Transaction:
        removed: Transaction | None = None

        def transform(record: Record) -> Record | None:
            nonlocal removed
            if record.get("id") != tx_id:
                return record
            removed = _convert(Transaction.from_dict, record, self.path.name)
            return None

        self._file.rewrite(transform)
        if removed is None:
            raise NotFoundError(f"id {tx_id} 인 거래가 없습니다.", "list 로 존재하는 id 를 확인하세요.")
        return removed

    def count_by_category(self, name: str) -> int:
        return sum(1 for r in self._file.iter_records() if r.get("category") == name)

    def reassign_category(self, old: str, new: str) -> int:
        return self._file.rewrite(
            lambda r: {**r, "category": new} if r.get("category") == old else r
        )


class CategoryStore:
    """categories.jsonl 전담."""

    def __init__(self, path: Path) -> None:
        self._file = JsonlFile(path)

    def ensure(self) -> bool:
        """파일을 만들고, 새로 만들었다면 기본 카테고리를 채운다(안 A). 새로 만들었으면 True."""
        created = self._file.ensure()
        if created:
            self._file.append_many({"name": n} for n in DEFAULT_CATEGORIES)
        return created

    def names(self) -> list[str]:
        return [r["name"] for r in self._file.iter_records() if "name" in r]

    def exists(self, name: str) -> bool:
        return name in self.names()

    def add(self, name: str) -> None:
        if self.exists(name):
            raise ConflictError(f"이미 있는 카테고리입니다: '{name}'", "category list 로 확인하세요.")
        self._file.append({"name": name})

    def remove(self, name: str) -> None:
        if self._file.rewrite(lambda r: None if r.get("name") == name else r) == 0:
            raise NotFoundError(f"없는 카테고리입니다: '{name}'", "category list 로 확인하세요.")


class BudgetStore:
    """budgets.jsonl 전담. 월 1개당 예산 1건."""

    def __init__(self, path: Path) -> None:
        self._file = JsonlFile(path)

    def ensure(self) -> bool:
        return self._file.ensure()

    def all(self) -> list[Budget]:
        budgets = [
            _convert(lambda r: Budget(month=str(r["month"]), amount=int(r["amount"])), r, "budgets.jsonl")
            for r in self._file.iter_records()
        ]
        return sorted(budgets, key=lambda b: b.month)

    def get(self, month: str) -> Budget | None:
        return next((b for b in self.all() if b.month == month), None)

    def set(self, month: str, amount: int) -> bool:
        """저장. 기존 월 예산을 덮어썼다면 True."""
        found = False

        def transform(record: Record) -> Record | None:
            nonlocal found
            if record.get("month") == month:
                found = True
                return {"month": month, "amount": amount}
            return record

        self._file.rewrite(transform)
        if not found:
            self._file.append({"month": month, "amount": amount})
        return found


class RecurringStore:
    """recurring.jsonl 전담 (보너스: 반복 내역 규칙)."""

    def __init__(self, path: Path) -> None:
        self._file = JsonlFile(path)

    def ensure(self) -> bool:
        return self._file.ensure()

    def all(self) -> list[RecurringRule]:
        return [_convert(RecurringRule.from_dict, r, "recurring.jsonl") for r in self._file.iter_records()]

    def add(self, rule_without_id: RecurringRule) -> RecurringRule:
        next_id = max((r.id for r in self.all()), default=0) + 1
        rule = replace(rule_without_id, id=next_id)
        self._file.append(rule.to_dict())
        return rule

    def remove(self, rule_id: int) -> None:
        if self._file.rewrite(lambda r: None if r.get("id") == rule_id else r) == 0:
            raise NotFoundError(f"id {rule_id} 인 반복 규칙이 없습니다.", "recurring list 로 확인하세요.")

    def count_by_category(self, name: str) -> int:
        return sum(1 for r in self._file.iter_records() if r.get("category") == name)

    def reassign_category(self, old: str, new: str) -> int:
        return self._file.rewrite(
            lambda r: {**r, "category": new} if r.get("category") == old else r
        )
