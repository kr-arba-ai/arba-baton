"""CLI의 실패를 LangChain의 모델 오류로 바꾼다.

`ModelError.is_retryable`을 따르므로 `ModelRetryMiddleware`가 다시 할 일과 바로 멈출 일을 스스로 구분한다.
"""

from __future__ import annotations

import re

from langchain_core.exceptions import (
    ContextOverflowError,
    IncompleteStreamError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelError,
    ModelNotFoundError,
    ModelRateLimitError,
)


class ClaudeCodeMissing(ModelError):
    """실행 파일을 찾지 못했다."""


class ClaudeCodeLoginRequired(ModelAuthenticationError):
    """로그인이 필요하다."""


class ClaudeCodeLimitReached(ModelRateLimitError):
    """구독 사용 한도에 닿았다. 풀리는 시각까지는 다시 해도 소용없다."""

    is_retryable = False


class ClaudeCodeExited(IncompleteStreamError):
    """답이 끝나기 전에 프로세스가 끝났다."""

    def __init__(self, message: str):
        Exception.__init__(self, message)


_RULES: list[tuple[re.Pattern[str], type[ModelError], str]] = [
    (
        re.compile(r"/login|not logged in|oauth|authentication|401", re.I),
        ClaudeCodeLoginRequired,
        "Claude Code 로그인이 필요합니다. 터미널에서 `claude`를 실행해 로그인해 주세요.",
    ),
    (
        re.compile(r"usage limit|hit your (?:\w+ )?limit|limit reached|out of (?:extra )?usage", re.I),
        ClaudeCodeLimitReached,
        "Claude 구독 사용 한도에 닿았습니다.",
    ),
    (
        re.compile(r"prompt is too long|context (?:window|length)", re.I),
        ContextOverflowError,
        "대화가 모델이 읽을 수 있는 길이를 넘었습니다.",
    ),
    (
        re.compile(r"model.{0,40}(?:not found|not exist|not available|no access)|404", re.I),
        ModelNotFoundError,
        "이 계정에서 쓸 수 없는 모델입니다.",
    ),
    (
        re.compile(r"rate limit|429|overloaded|529|5\d\d|timed? ?out|connection|network|socket", re.I),
        ModelAPIError,
        "모델 서버가 잠시 답하지 못했습니다.",
    ),
]


def classify(text: str) -> ModelError:
    """CLI가 남긴 오류 글을 알맞은 예외로 바꾼다. 원래 글도 함께 남긴다."""
    text = text.strip()[:1500]
    for pattern, kind, summary in _RULES:
        if pattern.search(text):
            return kind(f"{summary} ({text})")
    return ModelAPIError(f"Claude Code 실행이 실패했습니다. ({text or '이유를 알 수 없음'})")
