"""한 작업 안에서 사람의 답을 기다리는 방법.

LangGraph는 같은 물결(superstep)의 노드가 모두 끝나야 다음으로 넘어간다. 병렬 단계 A가 승인을 기다리며 바로
`interrupt()`로 멈추면, 사용자가 곧바로 허락해도 오래 걸리는 B가 끝날 때까지 A는 다시 움직이지 못한다.
그래서 다른 일이 움직이는 동안에는 자리에서 기다리고, 모두 멈췄을 때만 `interrupt()`로 내려놓는다.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from contextlib import contextmanager

QUIET = 1.0  # 이만큼 아무 일도 없으면 모두 멈춘 것으로 본다(초)


class Gate:
    def __init__(self) -> None:
        self._busy = 0
        self._since = time.monotonic()
        self._closing = False
        self._seats: dict[str, Seat] = {}

    @contextmanager
    def busy(self) -> Iterator[None]:
        """모델이나 도구가 움직이는 동안."""
        self._busy += 1
        try:
            yield
        finally:
            self._busy -= 1
            self._since = time.monotonic()

    @contextmanager
    def seat(self, approval_id: str) -> Iterator[Seat]:
        seat = self._seats[approval_id] = Seat(self)
        try:
            yield seat
        finally:
            del self._seats[approval_id]

    def answer(self, approval_id: str) -> bool:
        """답이 왔다고 알린다. 이미 자리를 떠났으면 False."""
        seat = self._seats.get(approval_id)
        if seat is None:
            return False
        seat.bell.set()
        return True

    def close(self) -> None:
        """기다리는 일을 모두 내려놓게 한다(일시 정지, 서버 종료)."""
        self._closing = True

    @property
    def still(self) -> bool:
        return self._closing or (self._busy == 0 and time.monotonic() - self._since > QUIET)


class Seat:
    def __init__(self, gate: Gate) -> None:
        self._gate = gate
        self.bell = asyncio.Event()

    async def answered(self) -> bool:
        """답이 오면 True, 다른 일이 모두 멈출 때까지 오지 않으면 False."""
        while not self.bell.is_set():
            if self._gate.still:
                return False
            try:
                await asyncio.wait_for(self.bell.wait(), 0.2)
            except TimeoutError:
                continue
        self.bell.clear()
        return True
