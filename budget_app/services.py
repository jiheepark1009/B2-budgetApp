"""서비스 계층: 비즈니스 규칙(검증 조합, 요약 계산, import/export, 백업).

저장소(storage)를 주입받아 사용하며, 화면 출력(print/input)은 하지 않는다.
"""

from __future__ import annotations

import csv
import heapq
import os
import tempfile
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from .decorators import logged, timed
from .errors import ConflictError, NotFoundError, ValidationError
from .models import (
    INCOME,
    ImportResult,
    MonthlySummary,
    RecurringRule,
    SearchCriteria,
    Transaction,
)
from .storage import BudgetStore, CategoryStore, RecurringStore, TransactionRepository
from .validators import (
    month_range,
    parse_amount,
    parse_category_name,
    parse_date,
    parse_tags,
    parse_type,
)

CSV_COLUMNS = ("date", "type", "category", "amount", "memo", "tags")
CSV_REQUIRED = ("date", "type", "category", "amount")


class CategoryService:
    def __init__(
        self,
        categories: CategoryStore,
        transactions: TransactionRepository,
        recurring: RecurringStore,
    ) -> None:
        self._categories = categories
        self._transactions = transactions
        self._recurring = recurring

    def list(self) -> list[str]:
        return sorted(self._categories.names())

    def require(self, name: str) -> None:
        if not self._categories.exists(name):
            raise NotFoundError(
                f"등록되지 않은 카테고리입니다: '{name}'",
                "category list 로 확인하거나 category add 로 먼저 등록하세요.",
            )

    @logged
    def add(self, name: str) -> str:
        name = parse_category_name(name)
        self._categories.add(name)
        return name

    @logged
    def remove(self, name: str, replace_with: str | None = None) -> tuple[int, int]:
        """삭제. 사용 중이면 --replace-with 없이는 막는다. (옮긴 거래 수, 옮긴 반복규칙 수) 반환."""
        name = parse_category_name(name)
        self.require(name)
        tx_used = self._transactions.count_by_category(name)
        rule_used = self._recurring.count_by_category(name)
        moved = (0, 0)
        if tx_used or rule_used:
            if replace_with is None:
                raise ConflictError(
                    f"'{name}' 카테고리를 사용하는 거래 {tx_used}건, 반복 규칙 {rule_used}건이 있어 삭제할 수 없습니다.",
                    f"--replace-with <다른카테고리> 로 대체하며 삭제하세요. (예: category remove {name} --replace-with etc)",
                )
            target = parse_category_name(replace_with)
            if target == name:
                raise ValidationError("대체 카테고리가 삭제 대상과 같습니다.", "다른 카테고리를 지정하세요.")
            self.require(target)
            # 순서 중요: 대체 먼저 -> 카테고리 삭제. 중간에 실패해도 '사용 중인데 없는 카테고리'는 생기지 않는다.
            moved = (
                self._transactions.reassign_category(name, target),
                self._recurring.reassign_category(name, target),
            )
        self._categories.remove(name)
        return moved


class TransactionService:
    def __init__(self, repo: TransactionRepository, categories: CategoryService) -> None:
        self._repo = repo
        self._categories = categories

    @logged
    @timed
    def add(
        self,
        *,
        type: str,
        date: str,
        amount: int,
        category: str,
        memo: str = "",
        tags: tuple[str, ...] = (),
        recurring_id: int | None = None,
    ) -> Transaction:
        self._categories.require(category)
        tx = Transaction(
            id=self._repo.next_id(),
            type=type,
            date=date,
            amount=amount,
            category=category,
            memo=memo,
            tags=tags,
            recurring_id=recurring_id,
        )
        self._repo.append_many([tx])
        return tx

    def _sorted_newest(
        self, items: Iterable[Transaction], limit: int | None
    ) -> list[Transaction]:
        """최신순(날짜 내림차순, 같으면 id 내림차순).

        limit 이 있으면 heapq.nlargest 로 '상위 N개'만 메모리에 유지 -> 전체 파일을 올리지 않는다.
        limit 이 없으면(전체 조회) 정렬을 위해 모두 모은다.
        """
        key = lambda t: (t.date, t.id)  # noqa: E731
        if limit:
            return heapq.nlargest(limit, items, key=key)
        return sorted(items, key=key, reverse=True)

    @logged
    @timed
    def list(self, limit: int | None) -> list[Transaction]:
        return self._sorted_newest(self._repo.iter_all(), limit)

    @logged
    @timed
    def search(self, criteria: SearchCriteria, limit: int | None) -> list[Transaction]:
        matched = (t for t in self._repo.iter_all() if criteria.matches(t))  # 제너레이터 식
        return self._sorted_newest(matched, limit)

    @logged
    def update(self, tx_id: int, **changes: Any) -> Transaction:
        if not changes:
            raise ValidationError(
                "수정할 항목이 지정되지 않았습니다.",
                "--date, --type, --category, --amount, --memo, --tags 중 하나 이상을 지정하세요.",
            )
        if "category" in changes:
            self._categories.require(changes["category"])
        return self._repo.update(tx_id, **changes)

    @logged
    def delete(self, tx_id: int) -> Transaction:
        return self._repo.delete(tx_id)

    # ---------------- export / import ----------------
    @logged
    @timed
    def export_csv(self, out: Path, date_from: str | None, date_to: str | None) -> int:
        """조건에 맞는 거래를 CSV 로 저장(스트리밍 + 임시파일 -> 교체). 저장 건수 반환."""
        criteria = SearchCriteria(date_from=date_from, date_to=date_to)
        out.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=out.parent, prefix=out.name + ".", suffix=".tmp")
        count = 0
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow(CSV_COLUMNS)
                for tx in self._repo.iter_all():
                    if criteria.matches(tx):
                        writer.writerow(
                            [tx.date, tx.type, tx.category, tx.amount, tx.memo, ",".join(tx.tags)]
                        )
                        count += 1
            os.replace(tmp_name, out)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return count

    def _iter_csv_rows(
        self, path: Path
    ) -> Iterator[tuple[int, dict[str, str] | None, str | None]]:
        """[제너레이터] (줄 번호, 검증된 행 | None, 오류 사유 | None). 파일은 한 행씩 읽는다."""
        known = set(self._categories.list())
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as fh:  # utf-8-sig: 엑셀 BOM 허용
                reader = csv.DictReader(fh)
                missing = [c for c in CSV_REQUIRED if c not in (reader.fieldnames or [])]
                if missing:
                    raise ValidationError(
                        f"CSV 헤더에 필수 컬럼이 없습니다: {', '.join(missing)}",
                        f"헤더는 {','.join(CSV_COLUMNS)} 형식(UTF-8)이어야 합니다.",
                    )
                for row in reader:
                    lineno = reader.line_num
                    try:
                        clean = {
                            "date": parse_date(row.get("date") or ""),
                            "type": parse_type(row.get("type") or ""),
                            "category": parse_category_name(row.get("category") or ""),
                            "amount": parse_amount(row.get("amount") or ""),
                            "memo": (row.get("memo") or "").strip(),
                            "tags": parse_tags(row.get("tags") or ""),
                        }
                        if clean["category"] not in known:
                            raise ValidationError(
                                f"등록되지 않은 카테고리: '{clean['category']}'",
                                "category add 로 먼저 등록하세요.",
                            )
                    except ValidationError as exc:
                        yield lineno, None, exc.message
                    else:
                        yield lineno, clean, None  # type: ignore[misc]
        except UnicodeDecodeError:
            raise ValidationError(
                f"CSV 파일이 UTF-8 인코딩이 아닙니다: {path.name}",
                "엑셀에서 'CSV UTF-8' 형식으로 다시 저장한 뒤 가져오세요.",
            ) from None

    @logged
    @timed
    def import_csv(self, path: Path, skip_errors: bool = False) -> ImportResult:
        """CSV 일괄 등록.

        기본(전부-아니면-전무): 1차 검증에서 오류가 하나라도 있으면 아무것도 저장하지 않는다.
        skip_errors=True: 오류 행만 건너뛰고 나머지를 저장하며, 건너뛴 행을 리포트한다.
        """
        if not path.is_file():
            raise NotFoundError(f"파일이 없습니다: {path}", "--from 경로를 확인하세요.")
        result = ImportResult()
        # 1차 패스: 검증만 (메모리에 행을 쌓지 않는다)
        for lineno, row, error in self._iter_csv_rows(path):
            if row is None:
                result.skipped += 1
                if len(result.errors) < 20:
                    result.errors.append(f"{lineno}번째 줄: {error}")
        if result.skipped and not skip_errors:
            detail = "; ".join(result.errors[:5])
            raise ValidationError(
                f"CSV 에 잘못된 행이 {result.skipped}개 있어 아무것도 가져오지 않았습니다. ({detail})",
                "CSV 를 고쳐 다시 실행하거나, 정상 행만 가져오려면 --skip-errors 를 사용하세요.",
            )
        # 2차 패스: 유효 행만 스트리밍으로 추가
        next_id = self._repo.next_id()

        def build() -> Iterator[Transaction]:
            nonlocal next_id
            for _, row, _ in self._iter_csv_rows(path):
                if row is None:
                    continue
                yield Transaction(id=next_id, **row)  # type: ignore[arg-type]
                next_id += 1

        result.imported = self._repo.append_many(build())
        return result


class ReportService:
    """월별 요약 계산."""

    def __init__(self, repo: TransactionRepository, budgets: BudgetStore) -> None:
        self._repo = repo
        self._budgets = budgets

    @logged
    @timed
    def monthly_summary(self, month: str, top: int) -> MonthlySummary:
        start, end = month_range(month)
        summary = MonthlySummary(month=month)
        per_category: Counter[str] = Counter()
        for tx in self._repo.iter_all():  # 스트리밍 집계: 거래를 저장하지 않고 합계만 누적
            if not start <= tx.date <= end:
                continue
            summary.count += 1
            if tx.type == INCOME:
                summary.income += tx.amount
            else:
                summary.expense += tx.amount
                per_category[tx.category] += tx.amount
        summary.by_category = per_category.most_common(top)
        budget = self._budgets.get(month)
        summary.budget = budget.amount if budget else None
        return summary


class BudgetService:
    def __init__(self, budgets: BudgetStore) -> None:
        self._budgets = budgets

    @logged
    def set(self, month: str, amount: int) -> bool:
        return self._budgets.set(month, amount)

    def show(self, month: str | None) -> list[tuple[str, int]]:
        return [(b.month, b.amount) for b in self._budgets.all() if month in (None, b.month)]


class RecurringService:
    """보너스: 월급/월세 같은 반복 거래를 규칙으로 등록하고 특정 월에 생성."""

    def __init__(
        self,
        store: RecurringStore,
        transactions: TransactionService,
        repo: TransactionRepository,
        categories: CategoryService,
    ) -> None:
        self._store = store
        self._tx_service = transactions
        self._repo = repo
        self._categories = categories

    def list(self) -> list[RecurringRule]:
        return self._store.all()

    @logged
    def add(self, rule: RecurringRule) -> RecurringRule:
        self._categories.require(rule.category)
        return self._store.add(rule)

    @logged
    def remove(self, rule_id: int) -> None:
        self._store.remove(rule_id)

    @logged
    def apply(self, month: str) -> list[Transaction]:
        """해당 월에 아직 없는 반복 거래만 생성(여러 번 실행해도 중복 생성 X)."""
        start, end = month_range(month)
        existing = {
            (t.recurring_id, t.date)
            for t in self._repo.iter_all()
            if t.recurring_id is not None and start <= t.date <= end
        }
        created: list[Transaction] = []
        last_day = int(end[8:])
        for rule in self._store.all():
            date = f"{month}-{min(rule.day, last_day):02d}"  # 31일 규칙 -> 짧은 달 말일 보정
            if (rule.id, date) in existing:
                continue
            created.append(
                self._tx_service.add(
                    type=rule.type,
                    date=date,
                    amount=rule.amount,
                    category=rule.category,
                    memo=rule.memo,
                    tags=rule.tags,
                    recurring_id=rule.id,
                )
            )
        return created


class BackupService:
    def __init__(self, files: list[Path], backup_dir: Path) -> None:
        self._files = files
        self._backup_dir = backup_dir

    @logged
    def create(self, out_dir: Path | None = None) -> Path:
        """데이터 파일들을 타임스탬프가 붙은 zip 하나로 묶는다."""
        target_dir = out_dir or self._backup_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = target_dir / f"backup_{stamp}.zip"
        tmp = target.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in self._files:
                if f.exists():
                    zf.write(f, arcname=f.name)
        os.replace(tmp, target)
        return target
