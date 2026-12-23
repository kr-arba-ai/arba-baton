"""CLI가 기억하고 있는 대화 하나와, 모델의 한 차례(turn)에 나오는 이벤트.

CLI마다 다른 규약은 `claude`, `codex`, `antigravity`가 이 모양으로 바꾼다. 나머지 코드는 어떤 CLI인지 모른다.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import mcp_types as types
import orjson

from baton.llm.cli.bridge import ToolResult
from baton.llm.cli.transcript import Part


@dataclass(frozen=True)
class SessionConfig:
    """세션을 켤 때 정해지는 것들. 하나라도 다르면 다른 세션이다."""

    model: str
    effort: str
    system: str
    tools: tuple[types.Tool, ...] = ()
    server_tools: tuple[str, ...] = ()  # CLI가 스스로 실행하는 도구(웹 검색 등). CLI에서 쓰는 이름이다
    schema: Mapping[str, Any] | None = None

    @property
    def key(self) -> str:
        parts = [
            self.model,
            self.effort,
            self.system,
            [t.model_dump(mode="json", exclude_none=True) for t in self.tools],
            self.server_tools,
            self.schema,
        ]
        return hashlib.sha256(orjson.dumps(parts, default=str, option=orjson.OPT_SORT_KEYS)).hexdigest()


# ── 한 차례 동안 나오는 이벤트 ───────────────────────────────


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class Thinking:
    """생각하는 중. 내용은 오지 않고 대략의 토큰 수만 온다."""

    tokens: int


@dataclass(frozen=True)
class CallDelta:
    """도구 호출. 처음에는 id와 name이, 그 뒤로는 인자 JSON 조각이 온다."""

    index: int
    id: str | None
    name: str | None
    args: str


@dataclass(frozen=True)
class ServerTool:
    """CLI가 스스로 실행한 도구. `output`이 있으면 끝난 것이다."""

    id: str
    name: str
    args: dict[str, Any]
    output: str | None = None
    is_error: bool = False


@dataclass(frozen=True)
class Retrying:
    """모델 서버가 답하지 못해 CLI가 스스로 다시 부르는 중. 몇 분 걸리기도 한다."""


@dataclass(frozen=True)
class TurnEnd:
    stop_reason: str
    model: str
    usage: Usage
    structured: Any = None


Event = Text | Thinking | CallDelta | ServerTool | Retrying | TurnEnd


@dataclass
class Usage:
    """토큰 수. `input`에는 캐시에서 읽거나 캐시에 쓴 양이 들어 있지 않다."""

    input: int = 0
    cache_read: int = 0
    cache_5m: int = 0  # 캐시에 쓴 양. 짧게 두는 것(5분, 30분)과 길게 두는 것(1시간)의 값이 다르다
    cache_1h: int = 0
    output: int = 0
    thinking: int = 0


# ── 세션 ─────────────────────────────────────────────────────


class Session(ABC):
    def __init__(self, config: SessionConfig):
        self.config = config
        self.pending: set[str] = set()  # LangChain이 실행해 주기를 기다리는 도구 호출
        self.last_used = time.monotonic()

    @property
    @abstractmethod
    def alive(self) -> bool: ...

    @abstractmethod
    async def open(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    async def say(self, parts: Sequence[Part]) -> None:
        """사용자의 말을 준다."""

    @abstractmethod
    async def answer(self, results: Mapping[str, ToolResult]) -> None:
        """기다리던 도구 호출(`pending`)에 결과를 준다. CLI는 이어서 다음 차례를 시작한다."""

    @abstractmethod
    def turn(self) -> AsyncIterator[Event]:
        """모델이 말을 마치거나 이 앱의 도구를 부를 때까지의 이벤트. 마지막은 늘 `TurnEnd`다.

        구조화 출력을 요청했으면 그 JSON만 `Text`로 낸다. 앞에 덧붙인 말이 섞이면 JSON으로 읽을 수 없기 때문이다.
        """


class Waiting:
    """MCP로 들어온 도구 호출과 LangGraph가 준 결과를 id로 잇는다. 어느 쪽이 먼저 와도 된다."""

    def __init__(self) -> None:
        self._slots: dict[str, asyncio.Future[ToolResult]] = {}

    def _slot(self, call_id: str) -> asyncio.Future[ToolResult]:
        if call_id not in self._slots:
            self._slots[call_id] = asyncio.get_running_loop().create_future()
        return self._slots[call_id]

    async def result(self, call_id: str) -> ToolResult:
        return await asyncio.shield(self._slot(call_id))

    def give(self, call_id: str, result: ToolResult) -> None:
        slot = self._slot(call_id)
        if not slot.done():
            slot.set_result(result)

    def close(self) -> None:
        for slot in self._slots.values():
            if not slot.done():
                slot.set_result(ToolResult("대화가 끝나 실행하지 않았습니다.", True))


# ── CLI ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class Look:
    """CLI를 지금 쓸 수 있는지와 고를 수 있는 모델."""

    ready: bool
    detail: str
    models: list[str] = field(default_factory=list)


class Driver(Protocol):
    """CLI 하나를 다루는 법."""

    most: int  # 한꺼번에 열어 둘 수 있는 세션 수

    def session(self, config: SessionConfig) -> Session: ...

    def look(self) -> Look:
        """설치와 로그인을 확인한다. 몇 초 걸릴 수 있어 스레드에서 부른다."""
        ...

    async def close(self) -> None: ...
