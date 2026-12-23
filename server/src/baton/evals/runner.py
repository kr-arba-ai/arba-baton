"""평가 실행: 문제마다 진짜 작업을 돌리고, 끝나면 채점한다.

모델의 답은 매번 조금씩 다르다. 그래서 같은 문제를 여러 번(`repeat`) 돌려 통과한 비율로 본다.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from typing import Any

from langchain_core.messages import HumanMessage
from pydantic import TypeAdapter

from baton.db.pool import Db, js
from baton.domain.policy import RunOptions
from baton.domain.roles import REVIEWER
from baton.evals.checks import Check, Judged, Judgement, by_code, judge_request, summary
from baton.graph import prompts
from baton.graph.agents import run_agent
from baton.runtime.approvals import Decision
from baton.runtime.manager import Busy, NotFound, RunManager
from baton.workspace import Workspace

log = logging.getLogger(__name__)

AT_ONCE = 2  # 한꺼번에 돌릴 문제 수. 화면에서 시킨 작업의 자리를 다 차지하지 않게 한다
CHECKS: TypeAdapter[list[Check]] = TypeAdapter(list[Check])


class EvalRunner:
    def __init__(self, db: Db, manager: RunManager):
        self._db, self._manager = db, manager
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def start(self, set_id: str, *, label: str, options: RunOptions, repeat: int) -> str:
        cases = await self._db.rows("select id from eval_cases where set_id = %s order by position", (set_id,))
        if not cases:
            raise NotFound("문제가 없는 평가입니다")
        model = options.model or (await self._manager.config.values())["default_model"]
        options = options.model_copy(update={"model": model, "approval": "none"})  # 지켜보는 사람이 없으므로 묻지 않는다
        eval_id = secrets.token_hex(6)
        await self._db.run(
            "insert into eval_runs (id, set_id, label, model, options) values (%s, %s, %s, %s, %s)",
            (eval_id, set_id, label, model, js(options.model_dump())),
        )
        await self._db.many(
            "insert into eval_results (eval_run_id, case_id, trial) values (%s, %s, %s)",
            [(eval_id, case["id"], n) for case in cases for n in range(1, repeat + 1)],
        )
        self._launch(eval_id)
        return eval_id

    async def cancel(self, eval_id: str) -> None:
        if task := self._tasks.get(eval_id):
            task.cancel()
            await asyncio.wait({task})
        for row in await self._db.rows("select run_id from eval_results where eval_run_id = %s and status = 'running'", (eval_id,)):
            if row["run_id"]:
                try:
                    await self._manager.cancel(row["run_id"])
                except Busy:  # 그 사이에 끝났다
                    continue
        await self._db.run(
            "update eval_results set status = 'error', checks = '[]' where eval_run_id = %s and status in ('pending', 'running')",
            (eval_id,),
        )
        await self._db.run(
            "update eval_runs set status = 'cancelled', finished_at = now() where id = %s and status = 'running'", (eval_id,)
        )

    async def recover(self) -> None:
        for row in await self._db.rows("select id from eval_runs where status = 'running'"):
            self._launch(row["id"])

    async def close(self) -> None:
        for task in self._tasks.values():
            task.cancel()
        if self._tasks:
            await asyncio.wait(self._tasks.values())

    def _launch(self, eval_id: str) -> None:
        task = self._tasks[eval_id] = asyncio.create_task(self._run(eval_id), name=f"eval-{eval_id}")
        task.add_done_callback(lambda _: self._tasks.pop(eval_id, None))

    async def _run(self, eval_id: str) -> None:
        run = await self._db.row("select options from eval_runs where id = %s", (eval_id,))
        assert run is not None
        options, slots = RunOptions(**run["options"]), asyncio.Semaphore(AT_ONCE)
        waiting = await self._db.rows(
            "select r.*, c.goal, c.checks as rules from eval_results r join eval_cases c on c.id = r.case_id"
            " where r.eval_run_id = %s and r.status in ('pending', 'running') order by r.trial, c.position",
            (eval_id,),
        )

        async def one(item: dict[str, Any]) -> None:
            async with slots:
                try:
                    await self._solve(item, options)
                except Exception as error:
                    log.warning("평가 문제를 돌리지 못했습니다", exc_info=True)
                    await self._finish(item, "error", 0, [{"passed": False, "reason": str(error)}], {})

        await asyncio.gather(*(one(item) for item in waiting))
        await self._db.run("update eval_runs set status = 'done', finished_at = now() where id = %s", (eval_id,))

    async def _solve(self, item: dict[str, Any], options: RunOptions) -> None:
        manager, run_id = self._manager, item["run_id"]
        if run_id is None:  # 이미 있으면 서버가 다시 켜진 것이다. 하던 작업을 이어서 기다린다
            run_id = await manager.create(item["goal"], options, source="eval")
            await self._db.run(
                "update eval_results set status = 'running', run_id = %s where eval_run_id = %s and case_id = %s and trial = %s",
                (run_id, item["eval_run_id"], item["case_id"], item["trial"]),
            )
        run = await self._wait(run_id)
        if run["status"] != "done":
            await self._finish(item, "error", 0, [{"passed": False, "reason": run["error"] or run["status"]}], run)
            return
        # 기준도 함께 남긴다. 나중에 문제를 고쳐도 그때 무엇으로 채점했는지 알 수 있다
        rules = CHECKS.validate_python(item["rules"])
        results = [{"check": rule.model_dump(), **await self._grade(rule, run, item["goal"])} for rule in rules]
        passed, score = summary(results)
        await self._finish(item, "passed" if passed else "failed", score, results, await manager.runs.get(run_id) or run)

    async def _wait(self, run_id: str) -> dict[str, Any]:
        """끝날 때까지 기다린다. 되돌리기 어려운 명령은 거절하고, 질문에는 알아서 하라고 답한다."""
        manager = self._manager
        while True:
            await manager.wait(run_id)
            run = await manager.runs.get(run_id)
            if run is None:
                raise NotFound("작업이 지워졌습니다")
            pending = [a for a in await manager.services.approvals.pending() if a["run_id"] == run_id]
            if not pending:
                return run
            for approval in pending:
                skip = Decision(action="answer" if approval["kind"] == "question" else "reject", message="")
                await manager.decide(approval["id"], skip)

    async def _grade(self, check: Check, run: dict[str, Any], goal: str) -> dict[str, Any]:
        workspace = Workspace(self._manager.folder(run["id"]))
        if not isinstance(check, Judged):
            passed, reason = await asyncio.to_thread(by_code, check, run["report"], workspace)
            return {"passed": passed, "reason": reason}
        context, callbacks = await self._manager.context(run)
        reviewer = context.agents[REVIEWER]
        files = [f.path for f in await asyncio.to_thread(workspace.files, ".", 100)]
        request = HumanMessage(judge_request(goal, run["report"], files, check.criterion))
        started = time.monotonic()
        result = await run_agent(
            context,
            reviewer,
            [request],
            prompt=prompts.system(reviewer),
            schema=Judgement,
            tools=(),
            light=True,
            callbacks=callbacks,
        )
        judged: Judgement = result["structured_response"]
        log.debug("채점에 %.1f초", time.monotonic() - started)
        return {"passed": judged.passed, "reason": judged.reason}

    async def _finish(self, item: dict[str, Any], status: str, score: float, checks: list[dict[str, Any]], run: dict[str, Any]) -> None:
        took = (run["finished_at"] - run["started_at"]).total_seconds() if run.get("finished_at") and run.get("started_at") else 0
        await self._db.run(
            "update eval_results set status = %s, score = %s, checks = %s, cost_usd = %s, duration_ms = %s"
            " where eval_run_id = %s and case_id = %s and trial = %s",
            (status, score, js(checks), run.get("cost_usd", 0), round(took * 1000), item["eval_run_id"], item["case_id"], item["trial"]),
        )
