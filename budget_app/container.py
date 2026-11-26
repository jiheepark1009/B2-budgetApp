"""의존성 조립(Composition Root): 저장소와 서비스를 한곳에서 만들어 연결한다."""

from __future__ import annotations

from pathlib import Path

from .services import (
    BackupService,
    BudgetService,
    CategoryService,
    RecurringService,
    ReportService,
    TransactionService,
)
from .storage import BudgetStore, CategoryStore, RecurringStore, TransactionRepository


class Container:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.transactions = TransactionRepository(data_dir / "transactions.jsonl")
        self.categories = CategoryStore(data_dir / "categories.jsonl")
        self.budgets = BudgetStore(data_dir / "budgets.jsonl")
        self.recurring = RecurringStore(data_dir / "recurring.jsonl")

        self.category_service = CategoryService(self.categories, self.transactions, self.recurring)
        self.transaction_service = TransactionService(self.transactions, self.category_service)
        self.report_service = ReportService(self.transactions, self.budgets)
        self.budget_service = BudgetService(self.budgets)
        self.recurring_service = RecurringService(
            self.recurring, self.transaction_service, self.transactions, self.category_service
        )
        self.backup_service = BackupService(
            [self.transactions.path, data_dir / "categories.jsonl", data_dir / "budgets.jsonl", data_dir / "recurring.jsonl"],
            data_dir / "backups",
        )

    def initialize(self) -> list[str]:
        """저장 파일이 없으면 생성하고, 새로 만든 파일 이름 목록을 반환."""
        created: list[str] = []
        for name, store in (
            ("transactions.jsonl", self.transactions),
            ("categories.jsonl", self.categories),
            ("budgets.jsonl", self.budgets),
            ("recurring.jsonl", self.recurring),
        ):
            if store.ensure():
                created.append(name)
        return created
