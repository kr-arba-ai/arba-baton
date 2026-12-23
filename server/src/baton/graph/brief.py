"""여러 그래프가 함께 쓰는 배경: 오늘 날짜와 기억해 둔 것."""

from __future__ import annotations

from datetime import datetime

from langgraph.store.base import BaseStore

from baton.tools.people import MEMORY

WEEKDAYS = "월화수목금토일"


def today() -> str:
    now = datetime.now().astimezone()
    return f"오늘: {now:%Y-%m-%d} ({WEEKDAYS[now.weekday()]})"


async def remembered(store: BaseStore | None) -> list[str]:
    """전에 `remember` 도구로 적어 둔 것. 없으면 빈 목록."""
    saved = await store.asearch(MEMORY, limit=40) if store else []
    return ["전에 기억해 둔 것:\n" + "\n".join(f"- {item.value['text']}" for item in saved)] if saved else []
