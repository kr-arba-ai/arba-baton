"""지식에 하는 두 가지 일, 묻기와 위키 정리를 작업으로 시작한다."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Collection
from contextlib import suppress
from typing import Any

from baton.context import Services
from baton.db.config import Config
from baton.db.runs import Runs
from baton.domain.policy import RunOptions
from baton.domain.wiki import cite, clean_title, key
from baton.runtime.manager import Busy, NotFound, RunManager


class Librarian:
    def __init__(self, config: Config, runs: Runs, services: Services, manager: RunManager):
        self._config, self._runs, self._services, self._manager = config, runs, services, manager
        self._lock = asyncio.Lock()

    async def _options(self, model: str = "", effort: str = "") -> RunOptions:
        """개인정보 가리기처럼 늘 쓰는 선택은 그대로 따르고, 문서를 읽고 쓰는 데 필요 없는 것은 끈다."""
        values = await self._config.values()
        chosen = (model, effort) if model else (values["knowledge_model"], values["knowledge_effort"])
        fixed = {"model": chosen[0], "effort": chosen[1], "approval": "none", "web": False, "review": False, "budget_usd": None}
        return RunOptions(**{**values["options"], **fixed})

    async def ask(self, question: str, model: str = "", effort: str = "") -> str:
        """등록한 문서에 묻는다. 이어서 묻는 것은 끝난 작업에 이어서 요청하는 것과 같다."""
        return await self._manager.create(question, await self._options(model, effort), source="ask")

    async def build(self, ids: Collection[str] | None = None) -> str:
        """문서를 위키에 반영한다. 이미 정리하는 중이면 그 작업이 이어서 읽는다."""
        async with self._lock:
            running = await self.building()
            titles = await self._services.wiki.ask_for(ids, fresh=running is None)
            if not titles:
                raise Busy("위키에 반영할 문서가 없습니다")
            if running:
                return str(running["id"])
            message = f"문서 {len(titles)}개를 위키로 정리\n\n" + "\n".join(f"- {t}" for t in titles)
            return await self._manager.create(message, await self._options(), source="wiki")

    async def building(self) -> dict[str, Any] | None:
        """지금 돌고 있는 위키 정리."""
        latest = await self.latest()
        return latest if latest and latest["status"] in ("queued", "running", "waiting") else None

    async def latest(self) -> dict[str, Any] | None:
        found = await self._runs.find(sources=["wiki"], limit=1)
        return found[0] if found else None

    async def registered(self, ids: Collection[str]) -> None:
        """문서를 새로 등록했을 때. 바로 정리하기로 해 두었으면 시작한다."""
        if ids and (await self._config.values())["wiki_auto"]:
            with suppress(Busy):  # 읽을 글이 없는 문서였다
                await self.build(ids)

    async def keep(self, run_id: str, n: int) -> str:
        """물음의 답을 위키 글로 남긴다. 다시 묻지 않아도 되고, 에이전트도 읽는다."""
        turn = await self._runs.turn(run_id, n)
        if turn is None or not turn["report"]:
            raise NotFound("남길 답이 없습니다")
        names = await self._services.wiki.names()
        base = clean_title(turn["message"].strip().splitlines()[0]) or "물음"
        title, i = base, 2
        while key(title) in names:
            title, i = f"{base} ({i})", i + 1
        return await self._services.wiki.create(
            title=title,
            kind="answer",
            summary=first_sentence(turn["report"]),
            aliases=[],
            body=turn["report"],
            sources=turn["sources"],
            reason="물음의 답을 남김",
            run_id=run_id,
        )


def first_sentence(text: str, limit: int = 140) -> str:
    """답의 첫 문장. 목록에서 보여 줄 한 줄 요약으로 쓴다."""
    plain = re.sub(r"[*_`#>|]|^\s*[-+]\s|\[\[|\]\]", "", cite(text, lambda _: []), flags=re.M)
    line = next((stripped for raw in plain.splitlines() if (stripped := raw.strip())), "")
    sentence = re.split(r"(?<=[.!?。])\s", line, maxsplit=1)[0]
    return sentence if len(sentence) <= limit else f"{sentence[: limit - 1].rstrip()}…"
