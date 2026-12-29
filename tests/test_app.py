"""표준 라이브러리 unittest 로 작성한 통합 테스트.  실행: python -m unittest discover -v"""

import contextlib
import io
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from budget_app.cli import main
from budget_app.container import Container

SAMPLE = Path(__file__).resolve().parent.parent / "sample"


class AppTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "data"

    def run_cli(self, *argv: str, stdin: str = "") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch(
            "sys.stdin", io.StringIO(stdin)
        ):
            try:
                code = main(["--data-dir", str(self.dir), *argv])
            except SystemExit as exc:  # argparse 사용법 오류
                code = int(exc.code)
        return code, out.getvalue(), err.getvalue()

    def add(self, date: str, type_: str, category: str, amount: str, memo: str = "", tags: str = "") -> None:
        code, _, err = self.run_cli(
            "add", "--date", date, "--type", type_, "--category", category,
            "--amount", amount, "--memo", memo, "--tags", tags,
        )
        self.assertEqual(code, 0, err)

    def lines(self, name: str) -> list[dict]:
        text = (self.dir / name).read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines() if line]


class TestStorageAndInit(AppTestCase):
    def test_three_files_created_with_default_categories(self):
        code, out, _ = self.run_cli("category", "list")
        self.assertEqual(code, 0)
        for name in ("transactions.jsonl", "categories.jsonl", "budgets.jsonl"):
            self.assertTrue((self.dir / name).exists(), name)
        self.assertIn("food", out)
        self.assertIn("초기화", out)

    def test_data_persists_across_runs(self):
        self.add("2026-11-01", "expense", "food", "5000", "빵")
        code, out, _ = self.run_cli("list")  # 새 main() 호출 = 프로그램 재실행
        self.assertIn("빵", out)

    def test_repository_iter_all_is_generator(self):
        self.add("2026-11-01", "expense", "food", "5000")
        gen = Container(self.dir).transactions.iter_all()
        self.assertIsInstance(gen, types.GeneratorType)

    def test_corrupted_line_reports_line_number_without_traceback(self):
        self.add("2026-11-01", "expense", "food", "5000")
        with (self.dir / "transactions.jsonl").open("a", encoding="utf-8") as fh:
            fh.write("{broken json\n")
        code, _, err = self.run_cli("list")
        self.assertNotEqual(code, 0)
        self.assertIn("2번째 줄", err)
        self.assertNotIn("Traceback", err)


class TestAddListSearch(AppTestCase):
    def test_interactive_add_retries_on_invalid_input(self):
        stdin = "2026-99-99\n2026-11-02\nspend\nexpense\ngame\nn\nfood\n-5\n0\n7000\n라떼\n카페,음료\n"
        code, out, _ = self.run_cli("add", stdin=stdin)
        self.assertEqual(code, 0, out)
        self.assertIn("id: 1", out)
        self.assertEqual(out.count("✗"), 5)  # 날짜, type, 카테고리, 금액 2번
        tx = self.lines("transactions.jsonl")[0]
        self.assertEqual((tx["date"], tx["amount"], tx["tags"]), ("2026-11-02", 7000, ["카페", "음료"]))

    def test_list_is_newest_first_and_limited(self):
        self.add("2026-11-01", "expense", "food", "1000", "old")
        self.add("2026-11-20", "expense", "food", "2000", "new")
        self.add("2026-11-10", "expense", "food", "3000", "mid")
        _, out, _ = self.run_cli("list", "--limit", "2")
        self.assertLess(out.index("new"), out.index("mid"))
        self.assertNotIn("old", out)

    def test_search_filters(self):
        self.add("2026-11-01", "expense", "food", "1000", "김치찌개", "외식")
        self.add("2026-11-02", "expense", "transport", "1500", "지하철", "교통")
        self.add("2026-11-03", "income", "salary", "9000", "월급", "")
        _, out, _ = self.run_cli("search", "--category", "food")
        self.assertIn("김치찌개", out); self.assertNotIn("지하철", out)
        _, out, _ = self.run_cli("search", "--q", "지하")
        self.assertIn("지하철", out); self.assertNotIn("김치찌개", out)
        _, out, _ = self.run_cli("search", "--tag", "교통")
        self.assertIn("지하철", out)
        _, out, _ = self.run_cli("search", "--type", "income", "--from", "2026-11-03", "--to", "2026-11-30")
        self.assertIn("월급", out); self.assertNotIn("지하철", out)
        _, out, _ = self.run_cli("search", "--q", "없는키워드")
        self.assertIn("없습니다", out)

    def test_invalid_input_exit_codes(self):
        code, _, err = self.run_cli("add", "--date", "2026-02-30", "--type", "expense", "--category", "food", "--amount", "1")
        self.assertNotEqual(code, 0); self.assertIn("해결 힌트", err)
        code, _, err = self.run_cli("add", "--date", "2026-02-03", "--type", "expense", "--category", "nope", "--amount", "1")
        self.assertNotEqual(code, 0); self.assertIn("category add", err)
        code, _, _ = self.run_cli("list", "--limit", "abc")
        self.assertNotEqual(code, 0)


class TestUpdateDelete(AppTestCase):
    def test_update_and_delete(self):
        self.add("2026-11-01", "expense", "food", "1000", "a")
        self.add("2026-11-02", "expense", "food", "2000", "b")
        code, _, _ = self.run_cli("update", "--id", "1", "--amount", "1500", "--memo", "수정됨")
        self.assertEqual(code, 0)
        first = self.lines("transactions.jsonl")[0]
        self.assertEqual((first["amount"], first["memo"]), (1500, "수정됨"))
        code, out, _ = self.run_cli("delete", "--id", "1")
        self.assertEqual(code, 0)
        self.assertEqual([t["id"] for t in self.lines("transactions.jsonl")], [2])

    def test_missing_id_fails_and_file_untouched(self):
        self.add("2026-11-01", "expense", "food", "1000")
        before = (self.dir / "transactions.jsonl").read_bytes()
        for argv in (("delete", "--id", "99"), ("update", "--id", "99", "--amount", "5")):
            code, _, err = self.run_cli(*argv)
            self.assertNotEqual(code, 0)
            self.assertIn("없습니다", err)
        self.assertEqual((self.dir / "transactions.jsonl").read_bytes(), before)
        self.assertEqual([p.name for p in self.dir.glob("*.tmp")], [])  # 임시 파일 정리됨

    def test_update_without_fields_is_error(self):
        self.add("2026-11-01", "expense", "food", "1000")
        code, _, err = self.run_cli("update", "--id", "1")
        self.assertNotEqual(code, 0); self.assertIn("수정할 항목", err)

    def test_atomic_rewrite_keeps_original_if_write_fails(self):
        self.add("2026-11-01", "expense", "food", "1000")
        before = (self.dir / "transactions.jsonl").read_bytes()
        with mock.patch("budget_app.storage.os.replace", side_effect=OSError("disk error")):
            code, _, err = self.run_cli("delete", "--id", "1")
        self.assertNotEqual(code, 0)
        self.assertEqual((self.dir / "transactions.jsonl").read_bytes(), before)
        self.assertEqual(list(self.dir.glob("*.tmp")), [])


class TestSummaryBudgetCategory(AppTestCase):
    def test_summary_budget_usage_and_warning(self):
        self.add("2026-11-01", "income", "salary", "100000")
        self.add("2026-11-02", "expense", "food", "60000")
        self.add("2026-11-03", "expense", "rent", "30000")
        self.run_cli("budget", "set", "--month", "2026-11", "--amount", "80000")
        _, out, _ = self.run_cli("summary", "--month", "2026-11", "--top", "1")
        self.assertIn("100,000원", out)
        self.assertIn("90,000원", out)
        self.assertIn("10,000원", out)  # 잔액
        self.assertIn("112.5%", out)
        self.assertIn("초과", out)
        self.assertIn("food", out); self.assertNotIn("rent", out)  # TOP 1
        self.assertEqual(self.lines("budgets.jsonl"), [{"month": "2026-11", "amount": 80000}])

    def test_summary_no_data(self):
        _, out, _ = self.run_cli("summary", "--month", "2020-01")
        self.assertIn("데이터 없음", out)

    def test_budget_overwrite_keeps_single_record(self):
        self.run_cli("budget", "set", "--month", "2026-11", "--amount", "1000")
        self.run_cli("budget", "set", "--month", "2026-11", "--amount", "2000")
        self.assertEqual(self.lines("budgets.jsonl"), [{"month": "2026-11", "amount": 2000}])

    def test_category_add_duplicate_and_remove_flow(self):
        self.assertEqual(self.run_cli("category", "add", "hobby")[0], 0)
        self.assertNotEqual(self.run_cli("category", "add", "hobby")[0], 0)
        self.add("2026-11-01", "expense", "hobby", "1000")
        code, _, err = self.run_cli("category", "remove", "hobby")  # 사용 중 -> 차단
        self.assertNotEqual(code, 0); self.assertIn("--replace-with", err)
        code, out, _ = self.run_cli("category", "remove", "hobby", "--replace-with", "etc")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lines("transactions.jsonl")[0]["category"], "etc")
        self.assertNotIn("hobby", self.run_cli("category", "list")[1])
        self.assertEqual(self.run_cli("category", "add", "temp")[0], 0)
        self.assertEqual(self.run_cli("category", "remove", "temp")[0], 0)  # 미사용은 바로 삭제
        self.assertNotEqual(self.run_cli("category", "remove", "ghost")[0], 0)


class TestImportExport(AppTestCase):
    def test_import_sample_then_export_roundtrip(self):
        code, out, _ = self.run_cli("import", "--from", str(SAMPLE / "sample_import.csv"))
        self.assertEqual(code, 0, out)
        self.assertIn("6건", out)
        out_csv = Path(self._tmp.name) / "out.csv"
        code, out, _ = self.run_cli("export", "--out", str(out_csv), "--month", "2026-11")
        self.assertEqual(code, 0); self.assertIn("6건", out)
        header = out_csv.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(header, "date,type,category,amount,memo,tags")
        self.assertIn('"외식,점심"', out_csv.read_text(encoding="utf-8"))  # 태그의 쉼표는 따옴표로 보호

    def test_import_is_all_or_nothing_by_default(self):
        code, _, err = self.run_cli("import", "--from", str(SAMPLE / "sample_import_with_errors.csv"))
        self.assertNotEqual(code, 0)
        self.assertIn("4개", err); self.assertIn("--skip-errors", err)
        self.assertEqual(self.lines("transactions.jsonl"), [])  # 롤백: 아무것도 저장 안 됨

    def test_import_skip_errors_partial_success_with_report(self):
        code, out, _ = self.run_cli("import", "--from", str(SAMPLE / "sample_import_with_errors.csv"), "--skip-errors")
        self.assertEqual(code, 0)
        self.assertIn("2건을 가져왔습니다", out); self.assertIn("3번째 줄", out)
        self.assertEqual([t["id"] for t in self.lines("transactions.jsonl")], [1, 2])

    def test_import_errors(self):
        self.assertNotEqual(self.run_cli("import", "--from", "/no/such/file.csv")[0], 0)
        bad = Path(self._tmp.name) / "bad.csv"
        bad.write_text("date,amount\n2026-01-01,1\n", encoding="utf-8")
        code, _, err = self.run_cli("import", "--from", str(bad))
        self.assertNotEqual(code, 0); self.assertIn("필수 컬럼", err)
        bad.write_bytes(b"\xff\xfe\x00bad")  # UTF-8 이 아닌 파일
        code, _, err = self.run_cli("import", "--from", str(bad))
        self.assertNotEqual(code, 0); self.assertNotIn("Traceback", err)

    def test_import_non_utf8_csv_explains_how_to_fix(self):
        path = Path(self._tmp.name) / "kr.csv"
        path.write_bytes("date,type,category,amount,memo\n2026-01-01,expense,food,1000,점심\n".encode("euc-kr"))
        for extra in ((), ("--skip-errors",)):
            code, _, err = self.run_cli("import", "--from", str(path), *extra)
            self.assertEqual(code, 1)
            self.assertIn("UTF-8 인코딩이 아닙니다", err)
            self.assertIn("해결 힌트", err)
        self.assertEqual(self.lines("transactions.jsonl"), [])

    def test_export_requires_period(self):
        code, _, err = self.run_cli("export", "--out", str(Path(self._tmp.name) / "x.csv"))
        self.assertNotEqual(code, 0); self.assertIn("--month", err)


class TestBonus(AppTestCase):
    def test_backup_creates_timestamped_zip(self):
        self.add("2026-11-01", "expense", "food", "1000")
        code, out, _ = self.run_cli("backup")
        self.assertEqual(code, 0)
        zips = list((self.dir / "backups").glob("backup_*.zip"))
        self.assertEqual(len(zips), 1)

    def test_recurring_apply_is_idempotent_and_clamps_day(self):
        self.run_cli("recurring", "add", "--day", "31", "--type", "expense", "--category", "rent", "--amount", "700000", "--memo", "월세")
        code, out, _ = self.run_cli("recurring", "apply", "--month", "2026-02")
        self.assertEqual(code, 0); self.assertIn("2026-02-28", out)
        _, out, _ = self.run_cli("recurring", "apply", "--month", "2026-02")
        self.assertIn("새로 생성할 반복 거래가 없습니다", out)
        self.assertEqual(len(self.lines("transactions.jsonl")), 1)


class TestHelp(AppTestCase):
    def test_every_command_has_help(self):
        for cmd in ("add", "list", "search", "update", "delete", "summary", "budget", "category",
                    "export", "import", "backup", "recurring"):
            code, out, _ = self.run_cli(cmd, "--help")
            self.assertEqual(code, 0, cmd)
            self.assertIn("usage", out.lower())


if __name__ == "__main__":
    unittest.main()
