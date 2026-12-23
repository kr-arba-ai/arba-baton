"""작업의 실행을 관리한다: 시작, 일시 정지, 이어서 하기, 취소, 갈라 내기, 서버를 다시 켰을 때의 복구.

무엇부터 할지는 언제나 DB와 체크포인트를 보고 정한다. 그래서 처음 시작하는 일, 승인을 받고 깨어나는 일, 서버가 죽었다
살아나 이어 하는 일이 모두 같은 길(`_launch` → `_drive`)을 지난다.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import shutil
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, RemoveMessage
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphDrained
from langgraph.runtime import RunControl
from langgraph.types import Command, StateSnapshot, StreamMode

from baton.config import Settings
from baton.context import Meter, RunContext, Services
from baton.db.config import Config
from baton.db.pool import Db
from baton.db.runs import Runs
from baton.domain.plan import arrange
from baton.domain.policy import RunOptions
from baton.graph.build import Graph
from baton.graph.lead import staff, this_turn
from baton.graph.state import State
from baton.guard.vault import Vault
from baton.llm.errors import explain
from baton.llm.registry import split_spec
from baton.runtime.approvals import Decision, NotPending
from baton.runtime.bus import Bus
from baton.runtime.gate import Gate
from baton.runtime.recorder import Recorder
from baton.runtime.tracer import Tracer
from baton.workspace import IGNORED, Workspace

log = logging.getLogger(__name__)

RECURSION_LIMIT = 1000  # 에이전트의 반복은 ModelCallLimitMiddleware가, 계획과 검토의 반복은 노드가 막는다
STREAM: list[StreamMode] = ["messages", "custom", "tasks"]
SHUTDOWN_WAIT = 20.0  # 서버를 끌 때 하던 일이 매듭지어지기를 기다리는 시간(초)


class NotFound(LookupError):
    """없는 작업이나 체크포인트."""


class Busy(RuntimeError):
    """지금 상태에서는 할 수 없는 일."""


class BadPlan(ValueError):
    """사용자가 고친 계획을 실행할 수 없다."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class Active:
    """지금 돌고 있는 작업."""

    recorder: Recorder
    gate: Gate = field(default_factory=Gate)
    control: RunControl = field(default_factory=RunControl)
    intent: Literal["run", "pause", "shutdown"] = "run"
    nudged: bool = False  # 멈추려는 사이에 승인이 왔다
    task: asyncio.Task[None] | None = None

    def stop(self, intent: Literal["pause", "shutdown"]) -> None:
        """지금 하는 모델 호출이나 도구까지만 마치고 멈추게 한다."""
        self.intent = intent
        self.gate.close()
        self.control.request_drain(intent)


class RunManager:
    def __init__(
        self,
        settings: Settings,
        db: Db,
        bus: Bus,
        runs: Runs,
        config: Config,
        services: Services,
        graph: Graph,
        others: Mapping[str, Any] | None = None,
    ):
        """`others`는 팀이 하는 일과 흐름이 다른 작업의 그래프다. 작업의 출처(`source`)로 고른다."""
        self.settings, self.db, self.bus, self.runs, self.config, self.services, self.graph = (
            settings,
            db,
            bus,
            runs,
            config,
            services,
            graph,
        )
        self._others = others or {}
        self._active: dict[str, Active] = {}
        self._slots = asyncio.Semaphore(settings.max_runs)
        # 물음에는 다른 작업이 밀려 있어도 바로 답한다. 위키는 앞의 글을 보고 다음 글을 쓰므로 한 번에 하나만 정리한다
        self._lanes = {"ask": asyncio.Semaphore(settings.max_runs), "wiki": asyncio.Semaphore(1)}

    # 사용자가 하는 일 ------------------------------------------

    async def create(self, message: str, options: RunOptions, *, files: Sequence[tuple[Path, str]] = (), source: str = "web") -> str:
        """새 작업을 만들고 시작한다. `files`는 (파일, 이름) 목록이고 작업 폴더로 복사한다."""
        model = options.model or (await self.config.values())["default_model"]
        split_spec(model)  # 틀린 이름이면 여기서 알려 준다
        run_id = secrets.token_hex(6)
        title = message.strip().splitlines()[0][:80]
        await self.runs.insert(run_id, title=title, model=model, options=options.model_dump(), source=source)
        await self._add_turn(run_id, message, files)
        await self._launch(run_id)
        return run_id

    async def send(self, run_id: str, message: str, *, files: Sequence[tuple[Path, str]] = ()) -> None:
        """끝난 작업에 이어서 요청한다. 앞의 대화와 작업 폴더를 그대로 이어받는다."""
        run = await self._idle(run_id)
        if run["status"] == "waiting":
            raise Busy("승인을 기다리는 중입니다. 먼저 답하거나 취소하세요")
        await self._add_turn(run_id, message, files)
        await self._launch(run_id)

    async def pause(self, run_id: str) -> None:
        active = self._active.get(run_id)
        if active is None:
            raise Busy("지금 돌고 있지 않습니다")
        active.stop("pause")
        await active.recorder.add("notice", level="info", text="하던 일을 마치고 멈춥니다")

    async def resume(self, run_id: str) -> None:
        """멈춘 곳부터 이어서 한다. 끝낸 단계가 하나도 없어 보고하지 못한 것이면 실패한 단계를 다시 한다."""
        run = await self._idle(run_id)
        if run["status"] not in ("paused", "failed", "cancelled"):
            raise Busy("이어서 할 일이 없습니다")
        state = await self._graph(run).aget_state(_thread(run_id))
        steps = this_turn(state.values).values() if state.values.get("turn") == run["turn"] else ()
        if steps and all(s["status"] in ("failed", "skipped") for s in steps):
            await self._reopen(run_id, state)
        await self.services.approvals.ask_budget_again(run_id)
        await self._launch(run_id)

    async def retry(self, run_id: str) -> None:
        """실패했거나 건너뛴 단계만 다시 한다. 끝난 단계의 결과는 그대로 쓴다."""
        run = await self._idle(run_id)
        await self._reopen(run_id, await self._graph(run).aget_state(_thread(run_id)))
        await self._launch(run_id)

    async def cancel(self, run_id: str) -> None:
        active = self._active.get(run_id)
        run = await self._run(run_id)
        if active is None and run["status"] not in ("queued", "running", "waiting", "paused"):
            raise Busy("이미 끝난 작업입니다")
        if active and active.task:
            active.task.cancel()
            await asyncio.wait({active.task}, timeout=30)
        await self.services.approvals.cancel(run_id)
        await (await self._recorder(run)).add("run.status", status="cancelled")

    async def decide(self, approval_id: str, decision: Decision) -> None:
        """승인 요청에 답하고, 기다리던 작업을 움직인다."""
        asked = await self.services.approvals.get(approval_id)
        if asked is None:
            raise NotPending("없는 요청입니다")
        if asked["kind"] == "plan" and decision.steps is not None:
            agents = await self.config.agents()
            _, problems = arrange(decision.steps, {a.id for a in staff(agents)})
            if problems:
                raise BadPlan(problems)
        decided = await self.services.approvals.decide(approval_id, decision)
        run = await self._run(asked["run_id"])
        recorder = await self._recorder(run)
        for row in decided:
            brief = {"action": decision.action, "message": decision.message}
            await recorder.add("approval.decided", row["step_id"], id=row["id"], kind=row["kind"], title=row["title"], **brief)
        if active := self._active.get(run["id"]):
            active.nudged = True
            for row in decided:
                active.gate.answer(row["id"])
        elif (await self._run(run["id"]))["status"] == "waiting":
            await self._launch(run["id"])

    async def fork(self, run_id: str, checkpoint_id: str, options: RunOptions | None = None) -> str:
        """지난 체크포인트에서 갈라 낸 새 작업. 원래 작업은 그대로 둔다.

        작업 폴더는 지금 모습을 복사한다. 체크포인트에는 파일이 들어 있지 않다.
        """
        run = await self._run(run_id)
        if run["source"] in self._others:
            raise Busy("팀이 한 작업만 갈라 낼 수 있습니다")
        snapshot = await self.graph.aget_state(_thread(run_id, checkpoint_id))
        if not snapshot.values.get("phase"):
            raise NotFound("그 시점에서는 이어 갈 수 없습니다")
        options = options or RunOptions(**run["options"])
        new_id, turn = secrets.token_hex(6), snapshot.values["turn"]
        await self.runs.insert(
            new_id,
            title=run["title"],
            model=options.model or run["model"],
            options=options.model_dump(),
            source="web",
            parent_id=run_id,
            forked_from={"checkpoint_id": checkpoint_id, "phase": snapshot.values["phase"]},
            vault=run["vault"],
            turn=turn,
        )
        await self.runs.copy(run_id, new_id, turn, snapshot.values.get("steps", {}))
        await asyncio.to_thread(self._copy_workspace, run_id, new_id)
        await self.graph.aupdate_state(_thread(new_id), snapshot.values, as_node=snapshot.values["phase"])
        await self._launch(new_id)
        return new_id

    async def delete(self, run_id: str) -> None:
        """작업과 그 기록, 체크포인트, 작업 폴더를 지운다."""
        await self._idle(run_id)
        await self.runs.delete(run_id)
        await self.graph.checkpointer.adelete_thread(run_id)  # type: ignore[union-attr]
        await asyncio.to_thread(shutil.rmtree, self.folder(run_id), ignore_errors=True)

    # 보기 ----------------------------------------------------

    def folder(self, run_id: str) -> Path:
        return self.settings.workspaces / run_id

    async def follow(self, run_id: str, after: int) -> AsyncIterator[dict[str, Any]]:
        """`after` 뒤의 사건을 처음부터 끝까지 빠짐없이, 한 번씩만 내보낸다.

        구독하는 순간의 번호까지는 DB에서 읽고 그다음은 알림으로 받는다. 쓰는 중이던 글은 그 사이에 끼워 보낸다.
        """
        with self.bus.listen(run_id) as queue:
            active = self._active.get(run_id)
            upto = active.recorder.seq if active else None
            typing = [(step_id, t.snapshot()) for step_id, t in active.recorder.typing.items()] if active else []
            for event in await self.runs.events(run_id, after):
                if upto is None or event["seq"] <= upto:
                    after = event["seq"]
                    yield event
            for step_id, shown in typing:
                yield {"kind": "typing", "step_id": step_id, "data": shown}
            while True:
                try:
                    event = await queue.get()
                except asyncio.QueueShutDown:  # 화면이 너무 느리다. 끊으면 다시 연결해 놓친 것부터 받는다
                    return
                if event.get("seq", after + 1) > after:
                    yield event

    async def checkpoints(self, run_id: str) -> list[dict[str, Any]]:
        """갈라 낼 수 있는 지점들. 최근 것이 앞에 온다."""
        found: list[dict[str, Any]] = []
        if (await self._run(run_id))["source"] in self._others:
            return found
        async for snapshot in self.graph.aget_state_history(_thread(run_id)):
            values = snapshot.values
            if not snapshot.next or not values.get("phase") or snapshot.next == ("__start__",):
                continue
            steps = this_turn(values)
            found.append(
                {
                    "id": snapshot.config["configurable"]["checkpoint_id"],
                    "at": snapshot.created_at,
                    "turn": values["turn"],
                    "phase": values["phase"],
                    "next": sorted(set(snapshot.next)),
                    "steps": len(steps),
                    "done": [s["title"] for s in steps.values() if s["status"] == "done"],
                }
            )
        return found

    async def wait(self, run_id: str) -> None:
        """작업이 멈출 때까지 기다린다(끝나거나, 실패하거나, 승인을 기다리며 내려놓을 때)."""
        if (active := self._active.get(run_id)) and active.task:
            await asyncio.wait({active.task})

    @property
    def busy(self) -> int:
        return len(self._active)

    # 서버를 켜고 끌 때 -------------------------------------------

    async def recover(self) -> None:
        """서버가 꺼질 때 돌고 있던 작업을 마지막 체크포인트부터 이어서 한다."""
        for run_id in await self.runs.unfinished():
            log.info("이어서 합니다: %s", run_id)
            await self._launch(run_id)

    async def close(self) -> None:
        """하던 모델 호출과 도구까지 마치고 멈춘다. 상태를 바꾸지 않으므로 다음에 켤 때 이어진다."""
        tasks = {a.task for a in self._active.values() if a.task}
        for active in self._active.values():
            active.stop("shutdown")
        if tasks:
            _, late = await asyncio.wait(tasks, timeout=SHUTDOWN_WAIT)
            for task in late:
                task.cancel()
            if late:
                await asyncio.wait(late, timeout=10)

    # 실행 ----------------------------------------------------

    async def _launch(self, run_id: str) -> None:
        run = await self._run(run_id)
        recorder = await self._recorder(run)
        if run_id in self._active:
            raise Busy("이미 돌고 있습니다")
        active = self._active[run_id] = Active(recorder)
        lane = self._lanes.get(run["source"], self._slots)
        active.task = asyncio.create_task(self._drive(run_id, active, lane), name=f"run-{run_id}")

    async def _drive(self, run_id: str, active: Active, lane: asyncio.Semaphore) -> None:
        """작업 하나를 끝나거나 멈출 때까지 돌리고, 어떻게 됐는지 남긴다."""
        record = active.recorder
        try:
            if lane.locked():
                await record.add("run.status", status="queued")
            async with lane:
                await record.add("run.status", status="running")
                while not await self._run_graph(run_id, active):
                    if active.intent == "pause":
                        await record.add("run.status", status="paused")
                    if active.intent != "run":
                        return
                    await record.add("run.status", status="waiting")
                    if not active.nudged:
                        return
                    await record.add("run.status", status="running")  # 상태를 바꾸는 사이에 답이 왔다
                await record.add("run.status", status="done")
        except GraphDrained:
            if active.intent == "pause":
                await record.add("run.status", status="paused")
        except asyncio.CancelledError:
            raise  # 상태는 취소한 쪽(cancel)이 남긴다. 서버를 끄는 중이면 남기지 않아야 다음에 이어진다
        except Exception as error:
            log.info("멈춘 작업 %s: %s", run_id, error, exc_info=log.isEnabledFor(logging.DEBUG))
            await record.add("run.status", status="failed", error=explain(error))
        finally:
            # 위의 마지막 확인(nudged)과 이 줄 사이에는 await가 없다. 그래서 답이 틈새로 사라지지 않는다.
            del self._active[run_id]

    async def _run_graph(self, run_id: str, active: Active) -> bool:
        """그래프를 끝까지 돌린다. 승인을 기다리며 멈췄으면 False."""
        run = await self._run(run_id)
        graph = self._graph(run)
        context, callbacks = await self.context(run, active)
        config: RunnableConfig = {
            **_thread(run_id),
            "callbacks": callbacks,
            "max_concurrency": context.options.max_parallel,
            "recursion_limit": RECURSION_LIMIT,
            "run_name": run["title"],
        }
        while True:
            active.nudged = False
            nodes: dict[str, tuple[str | None, float]] = {}
            async for part in graph.astream(
                await self._input(run),
                config,
                context=context,
                stream_mode=STREAM,
                subgraphs=True,
                version="v2",
                durability="sync",
                control=active.control,
            ):
                await self._note(active.recorder, part, nodes)
            waiting = [i.value["approval_id"] for i in (await graph.aget_state(config)).interrupts]
            if not waiting:
                return True
            if active.intent != "run" or not await self.services.approvals.decided(waiting):
                return False

    async def _input(self, run: dict[str, Any]) -> State | Command[Any] | None:
        """새 요청이면 그 내용, 승인을 받았으면 깨우는 신호, 아니면 None(멈춘 곳부터 이어서)."""
        state = await self._graph(run).aget_state(_thread(run["id"]))
        n = run["turn"]
        if state.values.get("turn") != n:
            turn = await self.runs.turn(run["id"], n)
            assert turn is not None
            attached = "\n\n붙인 파일: " + ", ".join(turn["files"]) if turn["files"] else ""
            return {"messages": [HumanMessage(turn["message"] + attached, id=f"turn-{n}")], "turn": n}
        asked = {i.value["approval_id"]: i.id for i in state.interrupts}
        decided = await self.services.approvals.decided(list(asked)) if asked else set()
        return Command(resume={asked[a]: True for a in decided}) if decided else None

    async def _note(self, record: Recorder, part: Any, nodes: dict[str, tuple[str | None, float]]) -> None:
        """그래프가 흘려보내는 것을 사건으로 남긴다."""
        data = part["data"]
        match part["type"]:
            case "custom":
                await record.add(data["kind"], data["step_id"], **data["data"])
            case "messages":
                chunk, about = data
                if about.get("show") and isinstance(chunk, AIMessageChunk):
                    record.type(chunk, about.get("step_id"), draft=about["show"] == "draft")
            case "tasks" if not part["ns"]:  # 맨 바깥 그래프의 노드만. 단계 안의 일은 step.* 사건이 보여 준다
                if "input" in data:
                    step_id = data["input"]["step"]["id"] if data["name"] == "step" else None
                    nodes[data["id"]] = (step_id, time.monotonic())
                    await record.add("node.started", step_id, id=data["id"], name=data["name"])
                elif data["id"] in nodes:
                    step_id, started = nodes.pop(data["id"])
                    ms = round((time.monotonic() - started) * 1000)
                    how = "error" if data["error"] else "waiting" if data["interrupts"] else "ok"
                    await record.add("node.finished", step_id, id=data["id"], name=data["name"], ms=ms, how=how)

    async def context(self, run: dict[str, Any], active: Active | None = None) -> tuple[RunContext, list[BaseCallbackHandler]]:
        """그래프에 넘길 문맥과, 모델 호출을 기록하는 콜백."""
        active = active or Active(await self._recorder(run))
        options, values = RunOptions(**run["options"]), await self.config.values()
        model, models = run["model"], self.services.models
        await models.catalog()  # 모델마다 받는 생각의 단계를 알아야 한다. 이미 확인해 두었으면 바로 돌아온다
        context = RunContext(
            run_id=run["id"],
            options=options,
            agents=await self.config.agents(),
            workspace=await asyncio.to_thread(Workspace(self.folder(run["id"])).create),
            vault=active.recorder.vault,
            meter=Meter(options.budget_usd, run["cost_usd"]),
            gate=active.gate,
            services=self.services,
            model=model,
            light_model=models.light(model, values["light_model"]),
            light_effort=values["light_effort"],
            fallback_models=models.backups(model, values["fallback_models"]),
            fallback_efforts=values["fallback_efforts"],
            efforts=values["efforts"],
            wiki_rules=values["wiki_rules"],
        )
        return context, [Tracer(self.db, active.recorder, context.meter, values["prices"])]

    # 도우미 ---------------------------------------------------

    def _graph(self, run: Mapping[str, Any]) -> Any:
        return self._others.get(run["source"], self.graph)

    async def _run(self, run_id: str) -> dict[str, Any]:
        run = await self.runs.get(run_id)
        if run is None:
            raise NotFound("없는 작업입니다")
        return run

    async def _idle(self, run_id: str) -> dict[str, Any]:
        if run_id in self._active:
            raise Busy("아직 일하는 중입니다. 끝난 뒤에 하거나 먼저 멈추세요")
        return await self._run(run_id)

    async def _recorder(self, run: dict[str, Any]) -> Recorder:
        """돌고 있는 작업이면 그 기록기를, 아니면 새 기록기를 준다. 작업마다 쓰는 곳은 늘 하나다."""
        run_id = run["id"]

        async def save(marks: dict[str, str]) -> None:
            await self.runs.save_vault(run_id, marks)

        seq = await self.runs.last_seq(run_id)
        if active := self._active.get(run_id):
            return active.recorder
        vault = Vault(run["vault"], enabled=RunOptions(**run["options"]).privacy, store=save)
        return Recorder(self.db, self.bus, run_id, vault, seq=seq, source=run["source"])

    async def _add_turn(self, run_id: str, message: str, files: Sequence[tuple[Path, str]]) -> None:
        workspace = await asyncio.to_thread(Workspace(self.folder(run_id)).create)
        names = [await asyncio.to_thread(workspace.copy_in, path, name) for path, name in files]
        n = await self.runs.add_turn(run_id, message, names)
        await (await self._recorder(await self._run(run_id))).add("turn.started", n=n, message=message, files=names)

    async def _reopen(self, run_id: str, state: StateSnapshot) -> None:
        """실패한 단계를 '아직 안 함'으로 되돌리고, 단계가 막 끝난 것처럼 이어 가게 한다."""
        values = state.values
        again = [key for key, s in this_turn(values).items() if s["status"] in ("failed", "skipped")] if values else []
        if not again:
            raise Busy("다시 할 단계가 없습니다")
        last = values["messages"][-1]
        update = {
            "steps": {key: {"status": "pending", "output": "", "error": "", "problems": []} for key in again},
            "messages": [RemoveMessage(id=last.id)] if isinstance(last, AIMessage) and last.id else [],
            "rounds": 0,
            "review": "",
            "report": "",
        }
        await self.graph.aupdate_state(_thread(run_id), update, as_node="step")
        await (await self._recorder(await self._run(run_id))).add("steps.reset", ids=again)

    def _copy_workspace(self, source: str, target: str) -> None:
        if self.folder(source).exists():
            shutil.copytree(self.folder(source), self.folder(target), ignore=shutil.ignore_patterns(*IGNORED), symlinks=True)


def _thread(run_id: str, checkpoint_id: str | None = None) -> RunnableConfig:
    where = {"thread_id": run_id}
    if checkpoint_id:
        where["checkpoint_id"] = checkpoint_id
    return {"configurable": where}
