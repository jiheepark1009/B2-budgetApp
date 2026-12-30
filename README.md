# B2-budgetApp · 콘솔 가계부 (budget_app)

> 기능이 많은 프로그램이 아니라, **예외 상황에서도 데이터가 안전한 작은 서비스**를 목표로 만든 Python 콘솔 가계부입니다.
> 표준 라이브러리만 사용하며 Python 3.10 이상에서 동작합니다.

## 1. 한눈에 보기

| 구분 | 내용 |
| --- | --- |
| 저장 포맷 | **JSONL** (한 줄 = JSON 객체 1개) |
| 저장 파일 | `transactions.jsonl` / `categories.jsonl` / `budgets.jsonl` (+ 보너스 `recurring.jsonl`) |
| 읽기 방식 | 제너레이터(`yield`) 스트리밍 — 파일을 한 번에 로드하지 않음 |
| 수정/삭제 | 임시 파일에 쓰고 `os.replace` 로 **원자적 교체** |
| 공통 기능 | 데코레이터 3종: `handle_errors`, `logged`, `timed` |
| 오류 처리 | 스택트레이스 대신 **원인 + 해결 힌트** 출력, 오류 시 종료 코드 ≠ 0 |
| 보너스 | 백업(`backup`), 반복 내역(`recurring`), 표 정렬 출력, 저장 원자성 강화 — **4개 모두 구현** |

## 2. 실행 방법

```bash
git clone https://github.com/jiheepark1009/B2-budgetApp.git
cd B2-budgetApp

python3 -m budget_app --help          # 전체 명령
python3 -m budget_app add             # 대화형 거래 추가
python3 -m budget_app list --limit 5
python3 -m unittest discover -v       # 테스트 25개 실행
```

- 모든 명령은 `--help` 를 지원합니다. (예: `python3 -m budget_app search --help`)
- 공통 옵션: `--data-dir <폴더>` (기본 `./data`), `--verbose` (실행 로그·시간을 화면에도 출력). 서브커맨드 앞/뒤 어디에 써도 됩니다.
- 옵션 표기는 리눅스 표준 `--` 로 통일했습니다.

## 3. 주요 명령 예시

```bash
# 거래 추가 (입력하지 않은 항목은 대화형으로 질문 → 잘못 입력하면 재입력 요구)
python3 -m budget_app add
python3 -m budget_app add --date 2026-11-03 --type expense --category food --amount 12000 --memo "점심" --tags 외식,점심

# 목록 / 검색 (모두 최신순)
python3 -m budget_app list --limit 10
python3 -m budget_app search --from 2026-11-01 --to 2026-11-30 --category food --type expense --q 점심 --tag 외식

# 수정(옵션 기반으로 고정) / 삭제
python3 -m budget_app update --id 3 --amount 15000 --memo "수정된 메모"
python3 -m budget_app delete --id 3

# 월별 요약 + 예산
python3 -m budget_app budget set --month 2026-11 --amount 800000
python3 -m budget_app budget show
python3 -m budget_app summary --month 2026-11 --top 3

# 카테고리
python3 -m budget_app category add hobby
python3 -m budget_app category list
python3 -m budget_app category remove hobby                      # 사용 중이면 차단
python3 -m budget_app category remove hobby --replace-with etc   # 거래를 etc 로 옮기고 삭제

# CSV 가져오기 / 내보내기
python3 -m budget_app import --from sample/sample_import.csv
python3 -m budget_app import --from sample/sample_import_with_errors.csv --skip-errors
python3 -m budget_app export --out out.csv --month 2026-11
python3 -m budget_app export --out out.csv --from 2026-11-01 --to 2026-11-15

# 보너스
python3 -m budget_app backup
python3 -m budget_app recurring add --day 25 --type income --category salary --amount 3000000 --memo 월급
python3 -m budget_app recurring apply --month 2026-12
```

### 명령 요약

| 명령 | 입력 방식 | 설명 |
| --- | --- | --- |
| `add` | 대화형(옵션으로 일부/전체 지정 가능) | 거래 추가, 저장 후 `id` 출력 |
| `list` | `--limit N` (기본 10, 0=전체) | 최신순 목록 |
| `search` | `--from --to --category --type --q --tag --limit` | 조건 검색, 최신순 |
| `update` | **옵션 기반(안 A)** `--id` + 바꿀 항목 | 없는 id → 오류 메시지 + 종료 코드 1 |
| `delete` | `--id` | 없는 id → 오류 메시지 + 종료 코드 1 |
| `summary` | `--month YYYY-MM` `--top N` | 수입/지출/잔액, 카테고리별 지출 TOP N, 예산 사용률·초과 경고 |
| `budget` | `set --month --amount` / `show [--month]` | 월 예산 저장·조회 |
| `category` | `add` / `list` / `remove [--replace-with]` | 사용 중 카테고리는 삭제 차단 또는 대체 후 삭제 |
| `export` | `--out` + (`--month` 또는 `--from/--to`) | CSV 저장 |
| `import` | `--from` [`--skip-errors`] | CSV 일괄 등록 |
| `backup` | `[--out-dir]` | 타임스탬프 zip 백업 |
| `recurring` | `add` / `list` / `remove` / `apply --month` | 월급·월세 등 반복 거래 |

## 4. 저장 파일 위치와 형식

기본 위치는 `./data/` 이며 `--data-dir` 로 바꿀 수 있습니다. 파일이 없으면 **첫 실행 때 자동 생성**하고 안내 메시지를 출력합니다.
카테고리 파일이 새로 만들어질 때는 **기본 카테고리(안 A)** `food, transport, rent, salary, etc` 를 자동으로 채웁니다.

```
data/
├── transactions.jsonl   # 거래
├── categories.jsonl     # 카테고리
├── budgets.jsonl        # 월 예산
├── recurring.jsonl      # 반복 규칙 (보너스)
├── app.log              # 실행 로그 (데코레이터가 기록)
└── backups/backup_YYYYmmdd_HHMMSS.zip
```

```jsonc
// transactions.jsonl  (한 줄에 거래 1건)
{"id": 1, "type": "expense", "date": "2026-11-03", "amount": 12000, "category": "food", "memo": "점심", "tags": ["외식", "점심"], "recurring_id": null}
// categories.jsonl
{"name": "food"}
// budgets.jsonl  (월 1건, 다시 설정하면 덮어씀)
{"month": "2026-11", "amount": 800000}
```

**왜 JSONL?** 줄 단위라 ① 제너레이터로 한 줄씩 스트리밍하기 쉽고 ② 추가(append)가 파일 끝에 한 줄만 쓰면 되며 ③ 일부 줄이 손상돼도 어느 줄인지 정확히 짚을 수 있습니다. (CSV 대비: `tags` 같은 리스트·null 을 그대로 표현 가능)

## 5. import / export CSV 스키마

| column | required | 설명 |
| --- | --- | --- |
| date | Y | `YYYY-MM-DD` |
| type | Y | `income` / `expense` |
| category | Y | **등록된** 카테고리 (없으면 `category add` 먼저) |
| amount | Y | 양의 정수 |
| memo | N | 문자열 |
| tags | N | 쉼표(`,`) 구분 문자열 — 쉼표가 있으면 따옴표로 감쌈 (`"외식,점심"`) |

- 공통: **UTF-8, 헤더 포함** (import 는 엑셀이 붙이는 BOM 도 허용)
- 예시: [`sample/sample_import.csv`](sample/sample_import.csv), 오류 행 포함 예시 [`sample/sample_import_with_errors.csv`](sample/sample_import_with_errors.csv)
- **import 오류 정책**: 기본은 *전부 성공 아니면 전무* — 잘못된 행이 하나라도 있으면 아무것도 저장하지 않고 줄 번호와 사유를 알려줍니다. `--skip-errors` 를 주면 정상 행만 저장하고 건너뛴 행을 리포트합니다.
- `export` 는 `--month` 또는 `--from/--to` 중 하나 이상이 **필수**입니다.

## 6. 구조 (계층별 책임)

```
budget_app/
├── __main__.py     # python -m budget_app 진입점
├── cli.py          # [CLI]     argparse 명령 정의, input()/print() 만 담당
├── container.py    # [조립]    저장소·서비스를 만들어 연결 (의존성 주입)
├── services.py     # [서비스]  비즈니스 규칙: 검증 조합, 요약, import/export, 백업, 반복
├── storage.py      # [저장소]  JSONL 파일 I/O, 스트리밍 읽기, 원자적 재작성
├── models.py       # [모델]    dataclass: Transaction, Budget, SearchCriteria, MonthlySummary …
├── validators.py   # 문자열 → 검증된 타입 변환 (CLI·CSV import 가 같은 규칙 공유)
├── decorators.py   # handle_errors / logged / timed
├── formatters.py   # 한글 폭을 고려한 표 정렬 출력
└── errors.py       # AppError(원인 + 힌트) 계층
```

의존 방향: `cli → services → storage → models` (아래 계층은 위 계층을 모릅니다)

| 클래스 | 책임 |
| --- | --- |
| `Transaction` (dataclass, frozen) | 거래 데이터. 수정은 `dataclasses.replace` 로 새 객체 생성 |
| `JsonlFile` | JSONL 파일 1개의 읽기(제너레이터)/추가/원자적 재작성 |
| `TransactionRepository` | 거래 ↔ 파일 레코드 변환, id 발급, update/delete |
| `CategoryStore`, `BudgetStore`, `RecurringStore` | 각 파일 전담 저장소 |
| `TransactionService` | add/list/search/update/delete/import/export |
| `CategoryService` | 카테고리 추가·삭제, 사용 중 처리 |
| `ReportService`, `BudgetService`, `RecurringService`, `BackupService` | 요약 / 예산 / 반복 / 백업 |
| `Container` | 위 객체들을 조립하는 한 곳 |

## 7. 핵심 설계 포인트

### 제너레이터 스트리밍
- `JsonlFile.iter_records()` → `TransactionRepository.iter_all()` 가 `yield` 로 **한 줄씩** 거래를 내보냅니다.
- `list`/`search` 는 `heapq.nlargest(limit, 제너레이터)` 로 **상위 N개만 메모리에 유지**하므로 거래가 많아도 메모리는 `O(limit)` 입니다.
- `summary` 는 거래를 저장하지 않고 합계만 누적, `import`/`export` 도 행 단위 스트리밍입니다.

### 데코레이터
| 데코레이터 | 적용 위치 | 하는 일 |
| --- | --- | --- |
| `@handle_errors` | `cli.run` | 모든 예외를 잡아 원인+힌트 출력, 종료 코드 반환 (트레이스백은 `app.log` 에만) |
| `@logged` | 서비스 메서드 | 호출/성공/실패 로그 |
| `@timed` | 서비스 메서드 | 실행 시간(ms) 측정·로그 (`--verbose` 로 화면 출력) |

### 파일 저장 안전장치
- `update`/`delete`/`category remove`/`budget set` → **임시 파일에 전체를 새로 쓰고 fsync 후 `os.replace`** — 쓰는 도중 실패해도 원본은 그대로이며 임시 파일은 정리됩니다.
- 변경 대상이 없으면(없는 id) 원본을 **건드리지 않습니다**.
- 추가(append)는 `fsync` 로 디스크 반영, 이전에 개행 없이 끊긴 파일이어도 줄이 붙지 않게 보호합니다.
- 손상된 줄을 만나면 `파일명의 N번째 줄이 손상되었습니다` 와 복구 힌트를 출력합니다.
- 카테고리 삭제는 **거래 이동 → 카테고리 삭제** 순서라 중간에 실패해도 '없는 카테고리를 쓰는 거래'가 생기지 않습니다.

### 입력 검증
날짜 형식·실존 여부, 금액(양의 정수), type(income/expense), 등록된 카테고리를 검증합니다. 대화형 입력은 **통과할 때까지 재입력**, 옵션 입력은 오류 메시지 + 종료 코드로 처리합니다. 대화형 `add` 에서 없는 카테고리를 입력하면 *즉석 등록* 여부를 묻습니다.

### 종료 코드
| 코드 | 의미 |
| --- | --- |
| `0` | 정상 |
| `1` | 처리 오류 (없는 id, 검증 실패, 파일 오류 등) |
| `2` | 사용법 오류 (argparse) |
| `130` | Ctrl+C 취소 |

## 8. 실행 화면 예시

```text
$ python3 -m budget_app list --limit 3
ID | 날짜       | 구분    | 카테고리 |      금액 | 메모          | 태그
---+------------+---------+----------+-----------+---------------+----------
 2 | 2026-11-05 | income  | salary   | 3,000,000 |               |
 1 | 2026-11-03 | expense | food     |    12,000 | 점심 김치찌개 | 외식,점심

$ python3 -m budget_app summary --month 2026-11
=== 2026-11 월별 요약 ===
총 수입 :       3,000,000원
총 지출 :          12,000원
잔  액  :       2,988,000원
...
[예산] 10,000원 중 12,000원 사용
       ████████████████████ 120.0%
       🚨 경고: 예산을 2,000원 초과했습니다!

$ python3 -m budget_app delete --id 99
[오류] id 99 인 거래가 없습니다.
[해결 힌트] list 로 존재하는 id 를 확인하세요.
$ echo $?
1
```

## 9. 한계와 개선 방향
- 동시에 두 프로세스가 쓰는 경우의 파일 잠금은 다루지 않습니다 (단일 사용자 콘솔 앱 가정).
- `next_id()`·`get()`·`update()` 는 파일을 처음부터 훑는 `O(n)` 이라 거래가 10만 건 이상이면 느려질 수 있습니다 → id 카운터 파일, 월별 파일 분할(`transactions-2026-11.jsonl`), 또는 SQLite 도입을 고려할 수 있습니다.
- 예산은 월 전체 지출 기준 1개이며 카테고리별 예산은 지원하지 않습니다.

## 10. 시연 절차 (연습용 데이터)

프로젝트 폴더에서 **위에서부터 순서대로** 실행합니다. `--data-dir data/practice` 를 쓰므로 실제 데이터(`data/`)의 거래는 바뀌지 않고, `data/practice` 는 git 에 올라가지 않습니다.

### 10-0. 처음부터 다시 시작

```bash
rm -rf data/practice data/broken
```

### 10-1. 정상 동작

**거래 6건 가져오기 → 대화형 추가** (7번 거래가 생깁니다. 입력 예: `2026-11-15` / `expense` / `food` / `9000` / `떡볶이` / `간식`)

```bash
python3 -m budget_app --data-dir data/practice import --from sample/sample_import.csv
```

```bash
python3 -m budget_app --data-dir data/practice add
```

**목록 · 검색 · 수정 · 삭제**

```bash
python3 -m budget_app --data-dir data/practice list --limit 5
```

```bash
python3 -m budget_app --data-dir data/practice search --category food --tag 외식
```

```bash
python3 -m budget_app --data-dir data/practice update --id 3 --amount 13000
```

```bash
python3 -m budget_app --data-dir data/practice delete --id 7
```

**저장 파일 확인 (재실행해도 데이터 유지)**

```bash
ls data/practice && cat data/practice/transactions.jsonl
```

**예산 초과 경고** (지출보다 적은 70만 원으로 설정)

```bash
python3 -m budget_app --data-dir data/practice budget set --month 2026-11 --amount 700000
```

```bash
python3 -m budget_app --data-dir data/practice summary --month 2026-11
```

**CSV 내보내기**

```bash
python3 -m budget_app --data-dir data/practice export --out data/practice/out.csv --month 2026-11 && cat data/practice/out.csv
```

**카테고리: 사용 중이면 삭제 차단 → 대체 후 삭제**

```bash
python3 -m budget_app --data-dir data/practice category remove transport; echo "종료 코드: $?"
```

```bash
python3 -m budget_app --data-dir data/practice category remove transport --replace-with etc
```

### 10-2. 오류 상황 (원인 + 해결 힌트, 종료 코드 확인)

각 명령 끝의 `echo` 가 종료 코드를 보여 줍니다. 모든 경우에 스택트레이스(`Traceback`)가 나오지 않아야 합니다.

**① 없는 id 삭제 → 1**

```bash
python3 -m budget_app --data-dir data/practice delete --id 99; echo "종료 코드: $?"
```

**② 없는 id 수정 → 1**

```bash
python3 -m budget_app --data-dir data/practice update --id 99 --amount 1000; echo "종료 코드: $?"
```

**③ 음수 금액 → 1**

```bash
python3 -m budget_app --data-dir data/practice add --date 2026-11-01 --type expense --category food --amount -5; echo "종료 코드: $?"
```

**④ 존재하지 않는 날짜 → 1**

```bash
python3 -m budget_app --data-dir data/practice add --date 2026-02-30 --type expense --category food --amount 1000; echo "종료 코드: $?"
```

**⑤ 등록되지 않은 카테고리 → 1**

```bash
python3 -m budget_app --data-dir data/practice add --date 2026-11-01 --type expense --category game --amount 1000; echo "종료 코드: $?"
```

**⑥ 명령 사용법 오류 → 2** (argparse 형식으로 출력)

```bash
python3 -m budget_app --data-dir data/practice list --limit abc; echo "종료 코드: $?"
```

**⑦ 없는 파일 가져오기 → 1**

```bash
python3 -m budget_app --data-dir data/practice import --from nofile.csv; echo "종료 코드: $?"
```

**⑧ 깨진 행이 섞인 CSV → 아무것도 저장하지 않음(롤백), 1**

```bash
python3 -m budget_app --data-dir data/practice import --from sample/sample_import_with_errors.csv; echo "종료 코드: $?"
```

**⑨ 같은 파일을 정상 행만 가져오기(부분 성공) → 2건 저장, 4건 리포트, 0**

```bash
python3 -m budget_app --data-dir data/practice import --from sample/sample_import_with_errors.csv --skip-errors; echo "종료 코드: $?"
```

**⑩ UTF-8 이 아닌 CSV → 1** (EUC-KR 파일을 만든 뒤 가져오기)

```bash
printf 'date,type,category,amount,memo\n2026-11-01,expense,food,1000,점심\n' | iconv -f UTF-8 -t EUC-KR > data/practice/euckr.csv
```

```bash
python3 -m budget_app --data-dir data/practice import --from data/practice/euckr.csv; echo "종료 코드: $?"
```

**⑪ 손상된 저장 파일 → 몇 번째 줄인지 안내, 1** (별도 폴더 `data/broken` 사용)

```bash
python3 -m budget_app --data-dir data/broken list
```

```bash
echo '{broken' >> data/broken/transactions.jsonl
```

```bash
python3 -m budget_app --data-dir data/broken list; echo "종료 코드: $?"
```

### 10-3. 보너스와 테스트

```bash
python3 -m budget_app --data-dir data/practice backup
```

```bash
python3 -m budget_app --data-dir data/practice recurring add --day 31 --type expense --category rent --amount 700000 --memo "월세"
```

**2월에 적용하면 28일로 보정되고, 한 번 더 실행해도 중복 생성되지 않습니다.**

```bash
python3 -m budget_app --data-dir data/practice recurring apply --month 2027-02
```

```bash
python3 -m budget_app --data-dir data/practice recurring apply --month 2027-02
```

```bash
python3 -m unittest discover -v
```
