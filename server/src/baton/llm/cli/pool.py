"""켜져 있는 세션 보관소.

LangChain은 호출할 때마다 대화 전체를 넘긴다. CLI는 대화를 스스로 기억한다. 그래서 대화 내용의 지문으로
"바로 앞까지의 대화를 이미 알고 있는 세션"을 찾아 새로 들어온 입력만 이어서 준다. 못 찾으면 새 세션을 켜고 기록을 글로 옮긴다.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage

from baton.llm.cli.session import Driver, Session, SessionConfig
from baton.llm.cli.transcript import cold_parts, fingerprint, split_after_last_ai, tool_results, user_parts

log = logging.getLogger(__name__)

IDLE_AFTER_ANSWER = 120.0  # 말을 마친 세션. 검증에서 되돌아오는 경우를 위해 잠깐 둔다
IDLE_ON_TOOLS = 900.0  # 도구 결과(사람의 승인 포함)를 기다리는 세션


class CliRuntime:
    """CLI마다 하나. 세션 수를 제한하고 쓰지 않는 세션을 닫는다."""

    def __init__(self, driver: Driver):
        self.driver = driver
        self._busy = 0  # 모델이 답하는 중인 세션 수
        self._idle: dict[str, Session] = {}
        self._closing: set[asyncio.Task[None]] = set()
        self._leaving = 0  # 닫는 중인 세션 수. 다 닫혀야 자리가 난다
        self._changed = asyncio.Condition()
        self._reaper: asyncio.Task[None] | None = None

    async def checkout(self, config: SessionConfig, messages: Sequence[BaseMessage]) -> tuple[Session, bool]:
        """(세션, 이어 쓰는지). 돌려받은 세션에는 새 입력이 이미 들어가 있다."""
        past, new = split_after_last_ai(messages)
        if past and (session := await self._take(fingerprint(config.key, past), new)):
            return session, True
        await self._reserve()
        session = self.driver.session(config)
        try:
            await session.open()
            await session.say(cold_parts(messages))
        except BaseException:
            self.discard(session)
            raise
        return session, False

    async def checkin(self, session: Session, messages: Sequence[BaseMessage]) -> None:
        """`messages`는 모델의 답까지 포함한 대화. 다음 호출이 이 대화로 시작하면 이 세션을 다시 쓴다."""
        key = fingerprint(session.config.key, messages)
        if old := self._idle.pop(key, None):  # 똑같은 대화를 아는 세션이 둘일 필요는 없다
            self._dismiss(old)
        self._idle[key] = session
        self._busy -= 1
        await self._notify()
        if self._reaper is None or self._reaper.done():
            self._reaper = asyncio.create_task(self._reap(), name="baton-cli-reaper")

    def discard(self, session: Session) -> None:
        """쓰던 세션을 돌려받지 않고 닫는다. CLI가 끝나는 데 1초쯤 걸릴 수 있어 부른 쪽을 기다리게 하지 않는다."""
        self._busy -= 1
        self._dismiss(session)

    async def close(self) -> None:
        if self._reaper:
            self._reaper.cancel()
        for session in self._idle.values():
            self._dismiss(session)
        self._idle.clear()
        await asyncio.gather(*self._closing)
        await self.driver.close()

    async def _take(self, key: str, new: Sequence[BaseMessage]) -> Session | None:
        session = self._idle.pop(key, None)
        if session is None:
            return None
        self._busy += 1
        results = tool_results(new)
        waiting = bool(session.pending)
        fits = (
            session.alive
            and all(isinstance(m, ToolMessage if waiting else HumanMessage) for m in new)
            and session.pending <= results.keys()
        )
        if fits:
            try:
                if waiting:
                    await session.answer(results)
                else:
                    await session.say(user_parts(new))
                return session
            except Exception as error:  # 그 사이 끝난 세션이다. 새로 켜면 된다
                log.info("이어 쓰려던 CLI 세션이 끝나 있어 새로 켭니다: %s", error)
            except BaseException:
                self.discard(session)
                raise
        self.discard(session)
        return None

    async def _reserve(self) -> None:
        """세션 자리 하나를 잡는다. 꽉 찼으면 가장 오래 쉰 세션을 닫고, 모두 일하는 중이면 기다린다."""
        async with self._changed:
            while self._busy + self._leaving + len(self._idle) >= self.driver.most:
                if self._idle and not self._leaving:
                    self._dismiss(self._idle.pop(min(self._idle, key=lambda k: self._idle[k].last_used)))
                await self._changed.wait()
            self._busy += 1

    async def _reap(self) -> None:
        while self._idle:
            await asyncio.sleep(5)
            now = time.monotonic()
            for key, session in list(self._idle.items()):
                if not session.alive or now - session.last_used > (IDLE_ON_TOOLS if session.pending else IDLE_AFTER_ANSWER):
                    self._dismiss(self._idle.pop(key))

    def _dismiss(self, session: Session) -> None:
        self._leaving += 1
        task = asyncio.create_task(self._end(session), name="baton-cli-close")
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    async def _end(self, session: Session) -> None:
        try:
            await session.close()
        except Exception:
            log.warning("CLI 세션을 닫지 못했습니다", exc_info=True)
        self._leaving -= 1
        await self._notify()

    async def _notify(self) -> None:
        async with self._changed:
            self._changed.notify_all()
