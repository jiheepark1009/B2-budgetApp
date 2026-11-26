"""애플리케이션 전용 예외.

모든 예외는 '원인(message)'과 '해결 힌트(hint)'를 함께 가진다.
CLI 계층의 데코레이터(handle_errors)가 이를 잡아 스택트레이스 없이 출력한다.
"""

from __future__ import annotations


class AppError(Exception):
    """사용자에게 그대로 보여줄 수 있는 오류의 기본 클래스."""

    exit_code = 1

    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


class ValidationError(AppError):
    """입력값 형식/범위 오류."""


class NotFoundError(AppError):
    """존재하지 않는 id/카테고리/월 등."""


class ConflictError(AppError):
    """이미 존재하거나, 사용 중이어서 처리할 수 없는 경우."""


class StorageError(AppError):
    """저장 파일 손상/읽기 실패."""
