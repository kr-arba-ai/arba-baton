"""켜져 있는 세션 보관소.

LangChain은 호출할 때마다 대화 전체를 넘긴다. CLI는 대화를 스스로 기억하는 프로세스다. 그래서 대화 내용의 지문으로
"바로 앞까지의 대화를 이미 알고 있는 세션"을 찾아 새로 들어온 입력만 이어서 준다. 못 찾으면 새 세션을 켜고 기록을 글로 옮긴다.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Sequence

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage

from baton.llm.claude_code.bridge import ToolBridge
from baton.llm.claude_code.session import ClaudeSession, Limits, SessionConfig
from baton.llm.claude_code.transcript import cold_content, fingerprint, split_after_last_ai, tool_results, user_content

log = logging.getLogger(__name__)

IDLE_AFTER_ANSWER = 120.0  # 말을 마친 세션. 검증에서 되돌아오는 경우를 위해 잠깐 둔다
IDLE_ON_TOOLS = 900.0  # 도구 결과(사람의 승인 포함)를 기다리는 세션


class ClaudeCodeRuntime:
    """앱에 하나. 프로세스 수를 제한하고 쓰지 않는 세션을 닫는다."""

    def __init__(self, max_processes: int = 6):
        self.bridge = ToolBridge()
        self.limits = Limits()
        self._max = max_processes
        self._idle: dict[str, ClaudeSession] = {}
        self._active = 0
        self._changed = asyncio.Condition()
        self._reaper: asyncio.Task[None] | None = None

    async def checkout(self, config: SessionConfig, messages: Sequence[BaseMessage]) -> tuple[ClaudeSession, bool]:
        """(세션, 이어 쓰는지). 돌려받은 세션에는 새 입력이 이미 들어가 있다."""
        past, new = split_after_last_ai(messages)
        if past and (session := await self._take(fingerprint(config.key, past), new)):
            return session, True
        await self._reserve()
        session = ClaudeSession(config, self.bridge, self.limits)
        try:
            await session.open()
            await session.say(cold_content(messages))
        except BaseException:
            await self.discard(session)
            raise
        return session, False

    async def checkin(self, session: ClaudeSession, messages: Sequence[BaseMessage]) -> None:
        """`messages`는 모델의 답까지 포함한 대화. 다음 호출이 이 대화로 시작하면 이 세션을 다시 쓴다."""
        key = fingerprint(session.config.key, messages)
        async with self._changed:
            old = self._idle.pop(key, None)
            self._idle[key] = session
            self._active -= 1
            self._changed.notify_all()
        if old:
            await old.close()
        if self._reaper is None or self._reaper.done():
            self._reaper = asyncio.create_task(self._reap(), name="baton-claude-reaper")

    async def discard(self, session: ClaudeSession) -> None:
        try:
            await session.close()
        finally:
            async with self._changed:
                self._active -= 1
                self._changed.notify_all()

    async def close(self) -> None:
        if self._reaper:
            self._reaper.cancel()
        sessions = list(self._idle.values())
        self._idle.clear()
        await asyncio.gather(*(s.close() for s in sessions), return_exceptions=True)
        await self.bridge.stop()

    @property
    def processes(self) -> int:
        return self._active + len(self._idle)

    async def _take(self, key: str, new: Sequence[BaseMessage]) -> ClaudeSession | None:
        async with self._changed:
            session = self._idle.pop(key, None)
            if session is None:
                return None
            self._active += 1
        results = tool_results(new)
        waiting = bool(session.pending)
        fits = (
            session.alive
            and all(isinstance(m, ToolMessage if waiting else HumanMessage) for m in new)
            and session.pending <= results.keys()
        )
        if fits:
            with contextlib.suppress(Exception):
                if waiting:
                    session.answer(results)
                else:
                    await session.say(user_content(new))
                return session
        await self.discard(session)
        return None

    async def _reserve(self) -> None:
        """프로세스 자리 하나를 잡는다. 꽉 찼으면 가장 오래 쉰 세션을 닫고, 모두 일하는 중이면 기다린다."""
        victim: ClaudeSession | None = None
        async with self._changed:
            while self._active + len(self._idle) >= self._max:
                if self._idle:
                    key = min(self._idle, key=lambda k: self._idle[k].last_used)
                    victim = self._idle.pop(key)
                    break
                await self._changed.wait()
            self._active += 1
        if victim:
            await victim.close()

    async def _reap(self) -> None:
        while self._idle:
            await asyncio.sleep(5)
            now = time.monotonic()
            async with self._changed:
                old = [
                    key
                    for key, s in self._idle.items()
                    if not s.alive or now - s.last_used > (IDLE_ON_TOOLS if s.pending else IDLE_AFTER_ANSWER)
                ]
                expired = [self._idle.pop(key) for key in old]
                self._changed.notify_all()
            for session in expired:
                await session.close()
