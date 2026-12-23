"""작업 표를 읽고 쓰는 SQL."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from baton.db.pool import Db, js

# 숫자(numeric)는 Decimal로 나와 JSON으로 보내기 불편하다. 화면에 쓸 값은 float로 바꿔 읽는다.
_COLUMNS = """
r.id, r.title, r.status, r.phase, r.model, r.options, r.plan, r.report, r.error, r.turn, r.source, r.parent_id, r.forked_from,
r.model_calls, r.input_tokens, r.cached_tokens, r.output_tokens, r.cost_usd::float8 as cost_usd,
r.created_at, r.started_at, r.finished_at, r.updated_at,
(select count(*) from approvals a where a.run_id = r.id and a.status = 'pending') as waiting_for"""


class Runs:
    def __init__(self, db: Db):
        self._db = db

    async def insert(
        self,
        run_id: str,
        *,
        title: str,
        model: str,
        options: dict[str, Any],
        source: str,
        parent_id: str | None = None,
        forked_from: dict[str, Any] | None = None,
        vault: dict[str, str] | None = None,
        turn: int = 0,
    ) -> None:
        await self._db.run(
            "insert into runs (id, title, model, options, source, parent_id, forked_from, vault, turn) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (run_id, title, model, js(options), source, parent_id, js(forked_from) if forked_from else None, js(vault or {}), turn),
        )

    async def get(self, run_id: str) -> dict[str, Any] | None:
        return await self._db.row(f"select {_COLUMNS}, r.vault from runs r where r.id = %s", (run_id,))

    async def find(
        self,
        *,
        text: str = "",
        status: str | None = None,
        sources: list[str] | None = None,
        limit: int = 30,
        before: datetime | None = None,
    ) -> list[dict[str, Any]]:
        return await self._db.rows(
            f"""select {_COLUMNS},
                       (select count(*) from steps s where s.run_id = r.id) as steps,
                       (select count(*) from steps s where s.run_id = r.id and s.status = 'done') as steps_done
                  from runs r
                 where (%(text)s = '' or r.title ilike '%%' || %(text)s || '%%'
                        or exists (select 1 from turns t where t.run_id = r.id and t.message ilike '%%' || %(text)s || '%%'))
                   and (%(status)s::text is null or r.status = %(status)s)
                   and r.source = any(%(sources)s)
                   and (%(before)s::timestamptz is null or r.created_at < %(before)s::timestamptz)
                 order by r.created_at desc limit %(limit)s""",
            {"text": text, "status": status, "sources": sources or ["web", "api", "mcp"], "before": before, "limit": limit},
        )

    async def detail(self, run_id: str) -> dict[str, Any] | None:
        """화면 하나를 그릴 모든 것. `last_seq` 뒤의 사건만 이어서 받으면 된다."""
        # 사건 번호를 먼저 읽는다. 나중에 읽으면 그 사이의 변화가 요약에도 사건에도 없는 것으로 보일 수 있다.
        last_seq = await self.last_seq(run_id)
        run, turns, steps, approvals = await asyncio.gather(
            self._db.row(f"select {_COLUMNS} from runs r where r.id = %s", (run_id,)),
            self._db.rows("select * from turns where run_id = %s order by n", (run_id,)),
            self._db.rows("select * from steps where run_id = %s order by position", (run_id,)),
            self._db.rows("select * from approvals where run_id = %s order by created_at", (run_id,)),
        )
        if run is None:
            return None
        return {"run": run, "turns": turns, "steps": steps, "approvals": approvals, "last_seq": last_seq}

    async def last_seq(self, run_id: str) -> int:
        return int(await self._db.value("select coalesce(max(seq), 0) as seq from events where run_id = %s", (run_id,)))

    async def events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        return await self._db.rows(
            "select seq, kind, step_id, data, created_at as at from events where run_id = %s and seq > %s order by seq", (run_id, after)
        )

    async def calls(self, run_id: str) -> list[dict[str, Any]]:
        return await self._db.rows(
            "select id, step_id, node, role, model, effort, status, error, input_tokens, cached_tokens, output_tokens, thinking_tokens,"
            " cost_usd::float8 as cost_usd, first_token_ms, duration_ms, created_at from model_calls where run_id = %s order by created_at",
            (run_id,),
        )

    async def call(self, call_id: str) -> dict[str, Any] | None:
        return await self._db.row("select *, cost_usd::float8 as cost_usd from model_calls where id = %s", (call_id,))

    async def add_turn(self, run_id: str, message: str, files: list[str]) -> int:
        """새 요청을 적고 몇 번째인지 돌려준다."""
        row = await self._db.row(
            "with next as (update runs set turn = turn + 1, report = '', error = '', updated_at = now() where id = %s returning turn)"
            " insert into turns (run_id, n, message, files) select %s, turn, %s, %s from next returning n",
            (run_id, run_id, message, js(files)),
        )
        assert row is not None
        return int(row["n"])

    async def turn(self, run_id: str, n: int) -> dict[str, Any] | None:
        return await self._db.row("select * from turns where run_id = %s and n = %s", (run_id, n))

    async def copy(self, source: str, target: str, turn: int, steps: dict[str, dict[str, Any]]) -> None:
        """갈라 낸 작업에 그때까지의 요청과 단계를 옮긴다. 단계의 상태는 체크포인트에 적힌 대로다."""
        await self._db.run(
            "insert into turns (run_id, n, message, files, plan, report, created_at, finished_at)"
            " select %s, n, message, files, plan, case when n < %s then report else '' end, created_at, finished_at"
            " from turns where run_id = %s and n <= %s",
            (target, turn, source, turn),
        )
        await self._db.many(
            "insert into steps (run_id, id, turn, position, title, role, instruction, after, outputs, done_when, status, output, error, problems)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    target, s["id"], s["turn"], i, s["title"], s["role"], s["instruction"], s["after"], s["outputs"], s["done_when"],
                    s["status"], s.get("output", ""), s.get("error", ""), js(s.get("problems", [])),
                )
                for i, s in enumerate(steps.values(), 1)
            ],
        )  # fmt: skip

    async def rename(self, run_id: str, title: str) -> None:
        await self._db.run("update runs set title = %s where id = %s", (title, run_id))

    async def save_vault(self, run_id: str, marks: dict[str, str]) -> None:
        await self._db.run("update runs set vault = %s where id = %s", (js(marks), run_id))

    async def unfinished(self) -> list[str]:
        """서버가 멈출 때 돌고 있던 작업."""
        return [r["id"] for r in await self._db.rows("select id from runs where status in ('queued', 'running') order by created_at")]

    async def delete(self, run_id: str) -> None:
        await self._db.run("delete from runs where id = %s", (run_id,))
