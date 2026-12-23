"""토큰 사용량을 돈으로 바꾼다. 단위는 100만 토큰당 달러.

Claude Code 구독으로 쓰면 실제로 청구되는 돈이 아니라 "API로 썼다면 얼마인지"를 뜻한다.
표에 없는 모델은 0으로 세지 않고 모른다(None)고 답한다. 설정의 `prices`로 더할 수 있다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float
    long_from: int = 0  # 입력이 이 길이를 넘으면
    long_factor: float = 1.0  # 모든 단가에 곱하는 값

    @classmethod
    def of(cls, raw: Mapping[str, Any]) -> Price:
        return cls(float(raw["input"]), float(raw["output"]), float(raw.get("cache_read", raw["input"])))


# https://platform.claude.com/docs/en/about-claude/pricing (2026-12-23 확인). 캐시 쓰기는 5분짜리가 입력의 1.25배, 1시간짜리가 2배다.
PRICES: dict[str, Price] = {
    "claude-fable-5-2": Price(8, 40, 0.20),
    "claude-fable-5-1": Price(10, 50, 0.25),
    "claude-fable-5": Price(10, 50, 1.0),
    "claude-opus-5-6": Price(4, 20, 0.20),
    "claude-opus-5-5": Price(4, 20, 0.20),
    "claude-opus-5": Price(5, 25, 0.5),
    "claude-opus-4-8": Price(5, 25, 0.5),
    "claude-opus-4-7": Price(5, 25, 0.5),
    "claude-opus-4-6": Price(5, 25, 0.5),
    "claude-sonnet-5-6": Price(2, 10, 0.10),
    "claude-sonnet-5-5": Price(2, 10, 0.10),
    "claude-sonnet-5": Price(2, 10, 0.2),
    "claude-sonnet-4-6": Price(3, 15, 0.3),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, long_from=100_000, long_factor=5),
    "claude-haiku-4-5": Price(1, 5, 0.1),
}
FREE = Price(0, 0, 0)
FREE_PROVIDERS = {"ollama", "demo"}

_DATE = re.compile(r"-\d{8}$")


@dataclass(frozen=True)
class Tokens:
    input: int = 0  # 캐시까지 더한 입력 전체
    cached: int = 0
    output: int = 0
    thinking: int = 0
    write_5m: int = 0
    write_1h: int = 0

    @classmethod
    def of(cls, usage: Mapping[str, Any] | None) -> Tokens:
        """LangChain의 `usage_metadata`에서 읽는다."""
        if not usage:
            return cls()
        detail = usage.get("input_token_details") or {}
        one_hour = detail.get("ephemeral_1h_input_tokens") or 0
        five_min = (detail.get("ephemeral_5m_input_tokens") or 0) + (detail.get("cache_creation") or 0)
        return cls(
            input=usage.get("input_tokens") or 0,
            cached=detail.get("cache_read") or 0,
            output=usage.get("output_tokens") or 0,
            thinking=(usage.get("output_token_details") or {}).get("reasoning") or 0,
            write_5m=five_min,
            write_1h=one_hour,
        )


def find_price(spec: str, custom: Mapping[str, Mapping[str, Any]] | None = None) -> Price | None:
    provider, _, model = spec.partition(":")
    if custom and (raw := custom.get(spec) or custom.get(model)):
        return Price.of(raw)
    if provider in FREE_PROVIDERS:
        return FREE
    return PRICES.get(_DATE.sub("", model))


def cost(spec: str, tokens: Tokens, custom: Mapping[str, Mapping[str, Any]] | None = None) -> float | None:
    price = find_price(spec, custom)
    if price is None:
        return None
    plain = max(tokens.input - tokens.cached - tokens.write_5m - tokens.write_1h, 0)
    dollars = (
        plain * price.input
        + tokens.cached * price.cache_read
        + tokens.write_5m * price.input * 1.25
        + tokens.write_1h * price.input * 2
        + tokens.output * price.output
    ) / 1_000_000
    return dollars * price.long_factor if price.long_from and tokens.input > price.long_from else dollars
