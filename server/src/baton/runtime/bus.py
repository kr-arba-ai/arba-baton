"""사건을 지금 보고 있는 화면들에 나눠 준다. 지난 기록은 DB에 있으므로 여기에는 남기지 않는다."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

ALL = "*"  # 모든 작업의 큰 변화(상태, 승인)만 흐르는 주제

Queue = asyncio.Queue[dict[str, Any]]


class Bus:
    def __init__(self) -> None:
        self._listeners: defaultdict[str, set[Queue]] = defaultdict(set)

    @contextmanager
    def listen(self, topic: str) -> Iterator[Queue]:
        queue: Queue = asyncio.Queue(maxsize=5000)
        self._listeners[topic].add(queue)
        try:
            yield queue
        finally:
            self._listeners[topic].discard(queue)
            if not self._listeners[topic]:
                del self._listeners[topic]

    def publish(self, topic: str, event: dict[str, Any]) -> None:
        for queue in list(self._listeners.get(topic, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:  # 너무 느린 화면. 끊으면 다시 연결해 DB에서 놓친 것부터 받는다
                queue.shutdown()
