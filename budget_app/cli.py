"""CLI 계층: argparse 명령 정의, 대화형 입력(input), 출력(print)만 담당한다."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date as date_cls
from pathlib import Path
from typing import Any, Callable, Sequence

from . import __version__
from .container import Container
from .decorators import handle_errors
from .errors import ValidationError
from .formatters import format_summary, format_transactions, money, render_table
from .models import RecurringRule, SearchCriteria
from .validators import (
    month_range,
    parse_amount,
    parse_category_name,
    parse_date,
    parse_day,
    parse_id,
    parse_limit,
    parse_month,
    parse_tags,
    parse_type,
)

DEFAULT_DATA_DIR = "./data"


# ---------------------------------------------------------------- argparse helpers
def _arg(parser_fn: Callable[[str], Any]) -> Callable[[str], Any]:
    """validators 의 ValidationError 를 argparse 가 이해하는 오류로 변환."""

    def convert(text: str) -> Any:
        try:
            return parser_fn(text)
        except ValidationError as exc:
            raise argparse.ArgumentTypeError(f"{exc.message} ({exc.hint})") from None

    convert.__name__ = parser_fn.__name__
    return convert


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--data-dir", default=argparse.SUPPRESS, help=f"데이터 저장 폴더 (기본: {DEFAULT_DATA_DIR})"
    )
    common.add_argument(
        "--verbose", action="store_true", default=argparse.SUPPRESS, help="실행 로그/시간을 stderr 에도 출력"
    )

    parser = argparse.ArgumentParser(
        prog="budget_app",
        description="콘솔 가계부 - 수입/지출 기록, 검색, 월별 요약, 예산 관리 (JSONL 파일 저장)",
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=f"budget_app {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    def add_cmd(name: str, help_: str, func: Callable[..., int]) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_, description=help_, parents=[common])
        p.set_defaults(func=func)
        return p

    # add (대화형 기본, 옵션으로 미리 지정 가능)
    p = add_cmd("add", "거래 추가 (입력하지 않은 항목은 대화형으로 질문)", cmd_add)
    p.add_argument("--date", help="YYYY-MM-DD")
    p.add_argument("--type", help="income | expense")
    p.add_argument("--category", help="등록된 카테고리")
    p.add_argument("--amount", help="양의 정수")
    p.add_argument("--memo", help="메모(선택)")
    p.add_argument("--tags", help="쉼표 구분 태그(선택)")

    # list
    p = add_cmd("list", "최신순 거래 목록", cmd_list)
    p.add_argument("--limit", type=_arg(parse_limit), default=10, help="표시 개수 (기본 10, 0=전체)")

    # search
    p = add_cmd("search", "조건 검색 (최신순)", cmd_search)
    p.add_argument("--from", dest="date_from", type=_arg(parse_date), help="시작일 YYYY-MM-DD")
    p.add_argument("--to", dest="date_to", type=_arg(parse_date), help="종료일 YYYY-MM-DD")
    p.add_argument("--category", type=_arg(parse_category_name), help="카테고리")
    p.add_argument("--type", type=_arg(parse_type), help="income | expense")
    p.add_argument("--q", help="메모에 포함된 키워드")
    p.add_argument("--tag", help="태그")
    p.add_argument("--limit", type=_arg(parse_limit), default=50, help="표시 개수 (기본 50, 0=전체)")

    # update (안 A: 옵션 기반으로 고정)
    p = add_cmd("update", "거래 수정 (옵션 기반: 바꿀 항목만 지정)", cmd_update)
    p.add_argument("--id", required=True, type=_arg(parse_id), help="수정할 거래 id")
    p.add_argument("--date", type=_arg(parse_date))
    p.add_argument("--type", type=_arg(parse_type))
    p.add_argument("--category", type=_arg(parse_category_name))
    p.add_argument("--amount", type=_arg(parse_amount))
    p.add_argument("--memo", help='새 메모 (빈 문자열 "" 로 지우기)')
    p.add_argument("--tags", type=_arg(parse_tags), help='쉼표 구분 새 태그 (빈 문자열 "" 로 지우기)')

    # delete
    p = add_cmd("delete", "거래 삭제", cmd_delete)
    p.add_argument("--id", required=True, type=_arg(parse_id), help="삭제할 거래 id")

    # summary
    p = add_cmd("summary", "월별 요약 + 예산 사용률", cmd_summary)
    p.add_argument("--month", type=_arg(parse_month), help="YYYY-MM (기본: 이번 달)")
    p.add_argument("--top", type=int, default=3, help="지출 TOP N 카테고리 (기본 3)")

    # budget set/show
    p = add_cmd("budget", "월 예산 설정/조회", lambda a, c: 0)
    bsub = p.add_subparsers(dest="action", metavar="<action>", required=True)
    bs = bsub.add_parser("set", help="예산 설정", parents=[common])
    bs.add_argument("--month", required=True, type=_arg(parse_month))
    bs.add_argument("--amount", required=True, type=_arg(parse_amount))
    bs.set_defaults(func=cmd_budget_set)
    bw = bsub.add_parser("show", help="예산 조회", parents=[common])
    bw.add_argument("--month", type=_arg(parse_month), help="생략하면 전체")
    bw.set_defaults(func=cmd_budget_show)

    # category add/list/remove
    p = add_cmd("category", "카테고리 관리", lambda a, c: 0)
    csub = p.add_subparsers(dest="action", metavar="<action>", required=True)
    ca = csub.add_parser("add", help="카테고리 추가", parents=[common])
    ca.add_argument("name")
    ca.set_defaults(func=cmd_category_add)
    cl = csub.add_parser("list", help="카테고리 목록", parents=[common])
    cl.set_defaults(func=cmd_category_list)
    cr = csub.add_parser("remove", help="카테고리 삭제(사용 중이면 --replace-with 필요)", parents=[common])
    cr.add_argument("name")
    cr.add_argument("--replace-with", help="사용 중인 거래를 옮길 대체 카테고리")
    cr.set_defaults(func=cmd_category_remove)

    # export / import
    p = add_cmd("export", "거래를 CSV 로 내보내기 (--month 또는 --from/--to 필수)", cmd_export)
    p.add_argument("--out", required=True, help="저장할 CSV 경로")
    p.add_argument("--month", type=_arg(parse_month))
    p.add_argument("--from", dest="date_from", type=_arg(parse_date))
    p.add_argument("--to", dest="date_to", type=_arg(parse_date))

    p = add_cmd("import", "CSV 에서 거래 일괄 가져오기", cmd_import)
    p.add_argument("--from", dest="source", required=True, help="가져올 CSV 경로")
    p.add_argument("--skip-errors", action="store_true", help="오류 행은 건너뛰고 정상 행만 저장")

    # backup (보너스)
    p = add_cmd("backup", "데이터 파일을 타임스탬프 zip 으로 백업", cmd_backup)
    p.add_argument("--out-dir", help="백업 폴더 (기본: <data-dir>/backups)")

    # recurring (보너스)
    p = add_cmd("recurring", "반복 내역(월급/월세 등) 관리", lambda a, c: 0)
    rsub = p.add_subparsers(dest="action", metavar="<action>", required=True)
    ra = rsub.add_parser("add", help="반복 규칙 추가", parents=[common])
    ra.add_argument("--day", required=True, type=_arg(parse_day), help="매월 며칠 (1~31)")
    ra.add_argument("--type", required=True, type=_arg(parse_type))
    ra.add_argument("--category", required=True, type=_arg(parse_category_name))
    ra.add_argument("--amount", required=True, type=_arg(parse_amount))
    ra.add_argument("--memo", default="")
    ra.add_argument("--tags", type=_arg(parse_tags), default=())
    ra.set_defaults(func=cmd_recurring_add)
    rl = rsub.add_parser("list", help="반복 규칙 목록", parents=[common])
    rl.set_defaults(func=cmd_recurring_list)
    rr = rsub.add_parser("remove", help="반복 규칙 삭제", parents=[common])
    rr.add_argument("--id", required=True, type=_arg(parse_id))
    rr.set_defaults(func=cmd_recurring_remove)
    rp = rsub.add_parser("apply", help="특정 월에 반복 거래 생성(중복 생성 안 함)", parents=[common])
    rp.add_argument("--month", required=True, type=_arg(parse_month))
    rp.set_defaults(func=cmd_recurring_apply)
    return parser


# ---------------------------------------------------------------- interactive input
def _prompt(label: str, parser_fn: Callable[[str], Any], default: str | None = None) -> Any:
    """검증에 통과할 때까지 재입력을 요구한다."""
    while True:
        raw = input(label)
        if not raw.strip() and default is not None:
            raw = default
        try:
            return parser_fn(raw)
        except ValidationError as exc:
            print(f"  ✗ {exc.message}\n    → {exc.hint}")


def _value_or_prompt(
    preset: str | None, label: str, parser_fn: Callable[[str], Any], default: str | None = None
) -> Any:
    """옵션으로 값이 주어졌으면 한 번만 검증(오류 시 종료), 없으면 대화형으로 질문."""
    if preset is not None:
        return parser_fn(preset)
    return _prompt(label, parser_fn, default)


def _ask_category(app: Container, preset: str | None) -> str:
    if preset is not None:
        return parse_category_name(preset)
    print(f"  등록된 카테고리: {', '.join(app.category_service.list())}")
    while True:
        name = _prompt("카테고리: ", parse_category_name)
        if name in app.category_service.list():
            return name
        print(f"  ✗ '{name}' 는 등록되지 않은 카테고리입니다.")
        if input("    새 카테고리로 등록할까요? (y/N): ").strip().lower() == "y":
            app.category_service.add(name)
            print(f"    ✓ 카테고리 '{name}' 등록 완료")
            return name


# ---------------------------------------------------------------- command handlers
def cmd_add(args: argparse.Namespace, app: Container) -> int:
    interactive = None in (args.date, args.type, args.category, args.amount)
    if interactive:
        print("== 거래 추가 ==")
    tx_date = _value_or_prompt(args.date, "날짜 (YYYY-MM-DD, 엔터=오늘): ", parse_date, date_cls.today().isoformat())
    tx_type = _value_or_prompt(args.type, "타입 (income/expense): ", parse_type)
    category = _ask_category(app, args.category)
    amount = _value_or_prompt(args.amount, "금액 (양의 정수): ", parse_amount)
    memo = args.memo if args.memo is not None else (input("메모 (선택, 엔터=없음): ").strip() if interactive else "")
    tags_text = args.tags if args.tags is not None else (input("태그 (선택, 쉼표 구분): ") if interactive else "")

    tx = app.transaction_service.add(
        type=tx_type, date=tx_date, amount=amount, category=category, memo=memo, tags=parse_tags(tags_text)
    )
    print(f"✓ 저장되었습니다. (id: {tx.id})")
    return 0


def _print_transactions(items: list[Any], empty_message: str) -> None:
    if not items:
        print(empty_message)
        return
    print(format_transactions(items))
    print(f"\n총 {len(items)}건 표시")


def cmd_list(args: argparse.Namespace, app: Container) -> int:
    items = app.transaction_service.list(args.limit)
    _print_transactions(items, "등록된 거래가 없습니다. 'add' 로 첫 거래를 추가해 보세요.")
    return 0


def cmd_search(args: argparse.Namespace, app: Container) -> int:
    criteria = SearchCriteria(
        date_from=args.date_from,
        date_to=args.date_to,
        category=args.category,
        type=args.type,
        q=args.q,
        tag=args.tag,
    )
    if criteria.date_from and criteria.date_to and criteria.date_from > criteria.date_to:
        raise ValidationError("--from 이 --to 보다 늦습니다.", "기간의 앞뒤를 바꿔 입력하세요.")
    items = app.transaction_service.search(criteria, args.limit)
    _print_transactions(items, "조건에 맞는 거래가 없습니다.")
    return 0


def cmd_update(args: argparse.Namespace, app: Container) -> int:
    changes: dict[str, Any] = {}
    for key in ("date", "type", "category", "amount"):
        if getattr(args, key) is not None:
            changes[key] = getattr(args, key)
    if args.memo is not None:
        changes["memo"] = args.memo.strip()
    if args.tags is not None:
        changes["tags"] = args.tags
    tx = app.transaction_service.update(args.id, **changes)
    print(f"✓ id {tx.id} 거래를 수정했습니다.")
    print(format_transactions([tx]))
    return 0


def cmd_delete(args: argparse.Namespace, app: Container) -> int:
    tx = app.transaction_service.delete(args.id)
    print(f"✓ id {tx.id} 거래를 삭제했습니다. ({tx.date} {tx.category} {tx.amount:,}원)")
    return 0


def cmd_summary(args: argparse.Namespace, app: Container) -> int:
    if args.top < 1:
        raise ValidationError("--top 은 1 이상이어야 합니다.", "예: --top 3")
    month = args.month or date_cls.today().strftime("%Y-%m")
    print(format_summary(app.report_service.monthly_summary(month, args.top)))
    return 0


def cmd_budget_set(args: argparse.Namespace, app: Container) -> int:
    overwritten = app.budget_service.set(args.month, args.amount)
    verb = "수정" if overwritten else "저장"
    print(f"✓ {args.month} 예산을 {money(args.amount)}으로 {verb}했습니다.")
    return 0


def cmd_budget_show(args: argparse.Namespace, app: Container) -> int:
    rows = app.budget_service.show(args.month)
    if not rows:
        print("설정된 예산이 없습니다. (budget set --month YYYY-MM --amount <금액>)")
        return 0
    print(render_table(["월", "예산(원)"], [[m, f"{a:,}"] for m, a in rows], ["left", "right"]))
    return 0


def cmd_category_add(args: argparse.Namespace, app: Container) -> int:
    name = app.category_service.add(args.name)
    print(f"✓ 카테고리 '{name}' 를 추가했습니다.")
    return 0


def cmd_category_list(args: argparse.Namespace, app: Container) -> int:
    names = app.category_service.list()
    print(f"카테고리 {len(names)}개: " + ", ".join(names))
    return 0


def cmd_category_remove(args: argparse.Namespace, app: Container) -> int:
    tx_moved, rule_moved = app.category_service.remove(args.name, args.replace_with)
    msg = f"✓ 카테고리 '{args.name.strip().lower()}' 를 삭제했습니다."
    if tx_moved or rule_moved:
        msg += f" (거래 {tx_moved}건, 반복 규칙 {rule_moved}건을 '{args.replace_with}' 로 이동)"
    print(msg)
    return 0


def cmd_export(args: argparse.Namespace, app: Container) -> int:
    if not (args.month or args.date_from or args.date_to):
        raise ValidationError(
            "export 는 기간 조건이 필요합니다.", "--month YYYY-MM 또는 --from/--to 를 지정하세요."
        )
    date_from, date_to = args.date_from, args.date_to
    if args.month:
        m_from, m_to = month_range(args.month)
        date_from = max(date_from, m_from) if date_from else m_from
        date_to = min(date_to, m_to) if date_to else m_to
    if date_from and date_to and date_from > date_to:
        raise ValidationError("기간이 올바르지 않습니다 (시작일 > 종료일).", "조건을 다시 확인하세요.")
    out = Path(args.out)
    count = app.transaction_service.export_csv(out, date_from, date_to)
    print(f"✓ {count}건을 내보냈습니다 -> {out.resolve()}")
    return 0


def cmd_import(args: argparse.Namespace, app: Container) -> int:
    result = app.transaction_service.import_csv(Path(args.source), skip_errors=args.skip_errors)
    print(f"✓ {result.imported}건을 가져왔습니다.")
    if result.skipped:
        print(f"⚠ 오류 {result.skipped}건은 건너뛰었습니다:")
        for line in result.errors:
            print(f"   - {line}")
    return 0


def cmd_backup(args: argparse.Namespace, app: Container) -> int:
    target = app.backup_service.create(Path(args.out_dir) if args.out_dir else None)
    print(f"✓ 백업 파일을 만들었습니다 -> {target}")
    return 0


def cmd_recurring_add(args: argparse.Namespace, app: Container) -> int:
    rule = app.recurring_service.add(
        RecurringRule(id=0, type=args.type, day=args.day, amount=args.amount,
                      category=args.category, memo=args.memo.strip(), tags=tuple(args.tags))
    )
    print(f"✓ 반복 규칙을 추가했습니다. (id: {rule.id}, 매월 {rule.day}일)")
    return 0


def cmd_recurring_list(args: argparse.Namespace, app: Container) -> int:
    rules = app.recurring_service.list()
    if not rules:
        print("등록된 반복 규칙이 없습니다.")
        return 0
    rows = [[str(r.id), f"매월 {r.day}일", r.type, r.category, f"{r.amount:,}", r.memo] for r in rules]
    print(render_table(["ID", "주기", "구분", "카테고리", "금액", "메모"], rows,
                       ["right", "left", "left", "left", "right", "left"]))
    return 0


def cmd_recurring_remove(args: argparse.Namespace, app: Container) -> int:
    app.recurring_service.remove(args.id)
    print(f"✓ 반복 규칙 {args.id} 을 삭제했습니다. (이미 생성된 거래는 유지됩니다)")
    return 0


def cmd_recurring_apply(args: argparse.Namespace, app: Container) -> int:
    created = app.recurring_service.apply(args.month)
    if created:
        print(f"✓ {args.month} 에 반복 거래 {len(created)}건을 생성했습니다.")
        print(format_transactions(created))
    else:
        print(f"{args.month} 에 새로 생성할 반복 거래가 없습니다. (규칙이 없거나 이미 생성됨)")
    return 0


# ---------------------------------------------------------------- entry points
def _setup_logging(data_dir: Path, verbose: bool) -> None:
    root = logging.getLogger("budget_app")
    root.setLevel(logging.INFO)
    root.handlers.clear()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(data_dir / "app.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        root.addHandler(fh)
    except OSError:
        pass  # 로그를 못 남겨도 본 기능은 계속 동작
    if verbose:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(logging.Formatter("[log] %(message)s"))
        root.addHandler(sh)


@handle_errors
def run(args: argparse.Namespace) -> int:
    # 공통 옵션은 default=SUPPRESS(서브커맨드 앞/뒤 어디에 써도 동작)이므로 여기서 기본값 적용
    data_dir = Path(getattr(args, "data_dir", DEFAULT_DATA_DIR))
    _setup_logging(data_dir, getattr(args, "verbose", False))
    app = Container(data_dir)
    created = app.initialize()
    if created:
        print(f"[초기화] 저장 파일을 새로 만들었습니다: {', '.join(created)}  (위치: {data_dir.resolve()})")
        print("         기본 카테고리: " + ", ".join(app.category_service.list()))
    return args.func(args, app)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)  # 사용법 오류는 argparse 가 메시지 + 종료 코드 2 로 처리
    return run(args)
