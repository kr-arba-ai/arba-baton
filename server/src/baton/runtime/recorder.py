"""작업 하나의 사건을 남긴다.

사건은 `events`에 차례대로 쌓고, 화면을 빨리 그리기 위한 요약(runs, turns, steps)도 같은 트랜잭션에서 고친다.
그래서 둘이 어긋나지 않는다. 쓰는 동안의 글자처럼 다시 볼 일이 없는 것은 저장하지 않고 화면에만 보낸다.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessageChunk
from langchain_core.utils.json import parse_partial_json
from psycopg import AsyncCursor
from psycopg.rows import DictRow

from baton.db.pool import Db, js
from baton.guard.vault import StreamUnmasker, Vault
from baton.runtime.bus import ALL, Bus

# 모델이 쓴 글이 담긴 사건. 가린 표식을 원래 값으로 되돌려 보여 준다. 도구에 실제로 들어간 값(tool.*)은 있는 그대로 보여 준다.
WRITTEN = {"message", "plan.ready", "step.finished", "check.failed", "review.finished", "report.ready"}
BROADCAST = {"run.status", "approval.opened", "approval.decided", "report.ready", "wiki.saved"}  # 목록과 알림에 쓰는 사건
FINAL = {"message", "tool.started", "plan.ready", "step.started", "step.finished", "report.ready"}  # 쓰던 글이 끝났다는 뜻인 사건
ENDED = ("done", "failed", "cancelled")
DRAFT_EVERY = 0.12  # 만들어지는 중인 계획을 화면에 보내는 간격(초)


@dataclass
class Typing:
    """모델이 지금 쓰고 있는 글."""

    id: str | None
    draft: bool  # 계획(JSON)을 쓰는 중
    unmask: StreamUnmasker
    text: str = ""
    thinking: int = 0  # 답을 쓰기 전에 생각한 토큰 수
    retrying: bool = False  # 모델 서버가 답하지 못해 다시 부르는 중
    shown: float = 0.0

    def snapshot(self) -> dict[str, Any]:
        text = "" if self.draft else self.text
        return {"id": self.id, "text": text, "thinking": self.thinking, "retrying": self.retrying}


class Recorder:
    def __init__(self, db: Db, bus: Bus, run_id: str, vault: Vault, *, seq: int = 0, source: str = "web"):
        self._db, self._bus, self.run_id, self.vault, self._source = db, bus, run_id, vault, source
        self._lock = asyncio.Lock()
        self.seq = seq  # 마지막으로 남긴 사건의 번호
        self.typing: dict[str | None, Typing] = {}  # 단계별로 지금 쓰고 있는 글. 중간에 들어온 화면에 먼저 보여 준다

    async def add(self, kind: str, step_id: str | None = None, /, **data: Any) -> None:
        """사건을 저장하고 화면에 보낸다."""
        if kind in WRITTEN:
            data = self.vault.unmask_all(data)
        async with self._lock:
            if kind == "step.started" and await self._already(step_id, data):
                return
            async with self._db.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
                await cur.execute(
                    "insert into events (run_id, seq, kind, step_id, data)"
                    " select %s, coalesce(max(seq), 0) + 1, %s, %s, %s from events where run_id = %s returning seq, created_at",
                    (self.run_id, kind, step_id, js(data), self.run_id),
                )
                row = await cur.fetchone()
                assert row is not None
                await self._project(cur, kind, step_id, data)
            # 번호를 고치는 줄과 알리는 줄 사이에 await가 없어야 한다.
            # 화면은 "이 번호까지는 DB에서, 그다음은 알림으로" 받는다(manager.follow).
            self.seq = row["seq"]
            if kind in FINAL:
                self.typing.pop(step_id, None)
            event = {"seq": self.seq, "kind": kind, "step_id": step_id, "data": data, "at": row["created_at"].isoformat()}
            self._bus.publish(self.run_id, event)
            if kind in BROADCAST:
                self._bus.publish(ALL, {**event, "run_id": self.run_id, "source": self._source})

    async def _already(self, step_id: str | None, data: dict[str, Any]) -> bool:
        """승인을 받고 이어 가면 LangGraph가 멈춘 노드를 처음부터 다시 부른다. 하던 시도를 새로 시작한 것처럼 남기지 않는다."""
        same = "select 1 from steps where run_id = %s and id = %s and status = 'running' and attempt = %s and model = %s"
        return await self._db.row(same, (self.run_id, step_id, data["attempt"], data["model"])) is not None

    def show(self, kind: str, step_id: str | None = None, /, **data: Any) -> None:
        """저장하지 않고 화면에만 보낸다."""
        self._bus.publish(self.run_id, {"kind": kind, "step_id": step_id, "data": data})

    def type(self, chunk: AIMessageChunk, step_id: str | None, *, draft: bool) -> None:
        """모델이 글을 쓰는 동안의 조각."""
        now = self.typing.get(step_id)
        if now is None or now.id != chunk.id:
            now = self.typing[step_id] = Typing(chunk.id, draft, StreamUnmasker(self.vault))
        if chunk.additional_kwargs.get("retries"):
            now.retrying = True
            self.show("retrying", step_id, id=now.id)
        if thought := chunk.additional_kwargs.get("thinking_tokens"):
            now.thinking, now.retrying = now.thinking + thought, False
            self.show("thinking", step_id, id=now.id, tokens=now.thinking)
        if not chunk.text:
            return
        now.retrying = False
        if draft:
            now.text += chunk.text
            if time.monotonic() - now.shown > DRAFT_EVERY:
                now.shown = time.monotonic()
                self.show("draft", step_id, **self.vault.unmask_all(parse_partial_json(now.text) or {}))
        elif text := now.unmask.feed(chunk.text):
            now.text += text
            self.show("delta", step_id, id=now.id, text=text)

    # 요약 고치기 -----------------------------------------------

    async def _project(self, cur: AsyncCursor[DictRow], kind: str, step_id: str | None, data: dict[str, Any]) -> None:
        run_id = self.run_id
        match kind:
            case "run.status":
                status = data["status"]
                await cur.execute(
                    "update runs set status = %s, error = %s, updated_at = now(),"
                    " started_at = case when %s = 'running' then coalesce(started_at, now()) else started_at end,"
                    " finished_at = case when %s then now() end where id = %s",
                    (status, data.get("error", ""), status, status in ENDED, run_id),
                )
                if status in ("failed", "cancelled"):  # 하다 만 단계. 이어서 하면 다시 '진행 중'이 된다
                    await cur.execute(
                        "update steps set status = 'cancelled', finished_at = now() where run_id = %s and status = 'running'", (run_id,)
                    )
            case "node.started":
                await cur.execute("update runs set phase = %s where id = %s", (data["name"], run_id))
            case "turn.started":
                await cur.execute("update steps set status = 'cancelled' where run_id = %s and status in ('pending', 'running')", (run_id,))
            case "plan.ready":
                plan = js({"title": data["title"], "summary": data["summary"]})
                await cur.execute(
                    "update runs set plan = %s, title = case when turn = 1 then %s else title end where id = %s",
                    (plan, data["title"], run_id),
                )
                await cur.execute("update turns set plan = %s where run_id = %s and n = %s", (plan, run_id, data["turn"]))
                await cur.execute("delete from steps where run_id = %s and turn = %s", (run_id, data["turn"]))
                await self._add_steps(cur, data["steps"], data["turn"])
            case "review.finished":
                await self._add_steps(cur, data["steps"], data["turn"])
            case "steps.reset":
                await cur.execute(
                    "update steps set status = 'pending', output = '', error = '', problems = '[]', started_at = null, finished_at = null"
                    " where run_id = %s and id = any(%s)",
                    (run_id, data["ids"]),
                )
                await cur.execute("update runs set report = '' where id = %s returning turn", (run_id,))
                if row := await cur.fetchone():
                    await cur.execute(
                        "update turns set report = '', finished_at = null where run_id = %s and n = %s", (run_id, row["turn"])
                    )
            case "step.started":
                await cur.execute(
                    "update steps set status = 'running', attempt = %s, model = %s, error = '', finished_at = null,"
                    " started_at = coalesce(started_at, now()) where run_id = %s and id = %s",
                    (data["attempt"], data["model"], run_id, step_id),
                )
            case "step.finished":
                await cur.execute(
                    "update steps set status = %s, output = %s, error = %s, problems = %s, finished_at = now() where run_id = %s and id = %s",
                    (data["status"], data["output"], data["error"], js(data["problems"]), run_id, step_id),
                )
            case "report.ready":
                await cur.execute(
                    "update runs set report = %s, title = case when turn = 1 then coalesce(%s, title) else title end where id = %s returning turn",
                    (data["report"], data.get("title"), run_id),
                )
                if row := await cur.fetchone():
                    await cur.execute(
                        "update turns set report = %s, sources = %s, finished_at = now() where run_id = %s and n = %s",
                        (data["report"], js(data.get("sources", [])), run_id, row["turn"]),
                    )

    async def _add_steps(self, cur: AsyncCursor[DictRow], steps: list[dict[str, Any]], turn: int) -> None:
        if not steps:
            return
        await cur.execute("select coalesce(max(position), 0) as last from steps where run_id = %s", (self.run_id,))
        row = await cur.fetchone()
        last = row["last"] if row else 0
        await cur.executemany(
            "insert into steps (run_id, id, turn, position, title, role, instruction, after, outputs, done_when)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (run_id, id) do nothing",
            [
                (self.run_id, s["id"], turn, last + i, s["title"], s["role"], s["instruction"], s["after"], s["outputs"], s["done_when"])
                for i, s in enumerate(steps, 1)
            ],
        )
