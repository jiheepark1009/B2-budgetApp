"""공통 관심사(cross-cutting concerns)를 비즈니스 로직에서 분리하는 데코레이터.

- handle_errors : 예외 -> '원인 + 해결 힌트' 출력 + 종료 코드 반환 (스택트레이스 숨김)
- logged        : 함수 호출/성공/실패를 로그 파일에 기록
- timed         : 실행 시간 측정 후 로그 기록
"""

from __future__ import annotations

import functools
import logging
import sys
import time
from typing import Any, Callable, TypeVar

from .errors import AppError

F = TypeVar("F", bound=Callable[..., Any])

logger = logging.getLogger("budget_app")


def _print_error(message: str, hint: str | None) -> None:
    print(f"[오류] {message}", file=sys.stderr)
    if hint:
        print(f"[해결 힌트] {hint}", file=sys.stderr)


def handle_errors(func: Callable[..., int]) -> Callable[..., int]:
    """CLI 최상위 함수용. 정상 0, 오류는 0이 아닌 종료 코드를 반환한다."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> int:
        try:
            return func(*args, **kwargs)
        except AppError as exc:
            logger.warning("AppError: %s", exc.message)
            _print_error(exc.message, exc.hint)
            return exc.exit_code
        except KeyboardInterrupt:
            print("\n[중단] 사용자가 작업을 취소했습니다. 저장된 데이터는 그대로입니다.", file=sys.stderr)
            return 130
        except EOFError:
            _print_error("입력이 중간에 끝났습니다.", "대화형 입력 대신 옵션(--date 등)을 사용해 보세요.")
            return 1
        except OSError as exc:
            logger.exception("OSError")
            _print_error(
                f"파일을 읽거나 쓰지 못했습니다: {exc.filename or ''} ({exc.strerror})",
                "경로와 권한을 확인하세요. (--data-dir 로 다른 폴더 지정 가능)",
            )
            return 1
        except Exception as exc:  # noqa: BLE001 - 최후의 방어선. 트레이스백은 로그 파일에만 남긴다.
            logger.exception("Unexpected error")
            _print_error(
                f"예기치 못한 오류가 발생했습니다: {type(exc).__name__}: {exc}",
                "data/app.log 에 상세 기록이 있습니다. 같은 문제가 반복되면 백업(backup) 후 문의하세요.",
            )
            return 1

    return wrapper


def logged(func: F) -> F:
    """서비스 메서드 호출/결과/실패를 로그로 남긴다."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        logger.info("CALL %s", func.__qualname__)
        try:
            result = func(*args, **kwargs)
        except Exception as exc:
            logger.info("FAIL %s: %s", func.__qualname__, exc)
            raise
        logger.info("DONE %s", func.__qualname__)
        return result

    return wrapper  # type: ignore[return-value]


def timed(func: F) -> F:
    """실행 시간(ms)을 로그에 남기고 wrapper.last_elapsed_ms 로도 노출한다."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            elapsed = (time.perf_counter() - start) * 1000
            wrapper.last_elapsed_ms = elapsed  # type: ignore[attr-defined]
            logger.info("TIME %s %.2f ms", func.__qualname__, elapsed)

    wrapper.last_elapsed_ms = 0.0  # type: ignore[attr-defined]
    return wrapper  # type: ignore[return-value]
