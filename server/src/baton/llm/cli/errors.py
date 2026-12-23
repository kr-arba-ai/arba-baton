"""CLI의 실패를 LangChain의 모델 오류로 바꾼다.

`ModelError.is_retryable`을 따르므로 `ModelRetryMiddleware`가 다시 할 일과 바로 멈출 일을 스스로 구분한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from langchain_core.exceptions import (
    ContextOverflowError,
    IncompleteStreamError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelError,
    ModelNotFoundError,
    ModelRateLimitError,
    ModelRefusalError,
)


@dataclass(frozen=True)
class Cli:
    """구독으로 쓰는 CLI. 실패를 사람의 말로 옮길 때 쓴다."""

    name: str
    plan: str  # 구독의 이름
    login: str  # 로그인하는 명령
    setting: str  # 실행 파일의 자리를 정하는 환경변수


class CliMissing(ModelError):
    """실행 파일을 찾지 못했다."""


class CliLoginRequired(ModelAuthenticationError):
    """로그인이 필요하다."""


class CliLimitReached(ModelRateLimitError):
    """구독 사용 한도에 닿았다. 풀리는 시각까지는 다시 해도 소용없다."""

    is_retryable = False


class CliExited(IncompleteStreamError):
    """답이 끝나기 전에 프로세스가 끝났다."""

    def __init__(self, message: str):
        Exception.__init__(self, message)


Kind = Literal["login", "limit", "long", "model", "refused", "busy", "other"]

_KINDS: dict[Kind, tuple[type[ModelError], str]] = {
    "login": (CliLoginRequired, "{0.name} 로그인이 필요합니다. 터미널에서 `{0.login}`을 실행해 로그인해 주세요."),
    "limit": (CliLimitReached, "{0.plan} 구독 사용 한도에 닿았습니다."),
    "long": (ContextOverflowError, "대화가 모델이 읽을 수 있는 길이를 넘었습니다."),
    "model": (ModelNotFoundError, "이 계정에서 쓸 수 없는 모델입니다."),
    "refused": (ModelRefusalError, "모델이 안전 정책 때문에 답하지 않았습니다."),
    "busy": (ModelAPIError, "모델 서버가 잠시 답하지 못했습니다."),
    "other": (ModelAPIError, "{0.name} 실행이 실패했습니다."),
}

_RULES: list[tuple[re.Pattern[str], Kind]] = [
    (re.compile(r"/login|not (?:logged|signed) in|sign in|oauth|(?:un)?authenticat|unauthorized|401", re.I), "login"),
    (re.compile(r"usage limit|hit your (?:\w+ )?limit|limit reached|out of (?:extra )?usage|quota|resource.?exhausted", re.I), "limit"),
    (re.compile(r"prompt is too long|context (?:window|length)", re.I), "long"),
    (re.compile(r"model.{0,40}(?:not found|not exist|not available|not recognized|no access)|invalid model|404", re.I), "model"),
    (re.compile(r"rate limit|429|overloaded|529|5\d\d|timed? ?out|connection|network|socket", re.I), "busy"),
]


def failure(cli: Cli, kind: Kind, detail: str = "") -> ModelError:
    """원래 글도 함께 남긴다."""
    error, summary = _KINDS[kind]
    text = summary.format(cli)
    return error(f"{text} ({detail.strip()[:1500]})" if detail.strip() else text)


def classify(cli: Cli, text: str) -> ModelError:
    """CLI가 남긴 오류 글을 알맞은 예외로 바꾼다."""
    kind: Kind = next((kind for pattern, kind in _RULES if pattern.search(text)), "other")
    return failure(cli, kind, text or "이유를 알 수 없음")
