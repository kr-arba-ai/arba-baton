"""실행 관리. 진짜 PostgreSQL에 저장하고 모델만 각본대로 답한다."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest
from langchain_core.exceptions import ModelConnectionError
from langchain_core.messages import AIMessage, ToolMessage

from baton.config import Settings
from baton.container import Container, open_container
from baton.domain.plan import StepSpec
from baton.domain.policy import RunOptions
from baton.runtime import approvals
from baton.runtime.approvals import Decision, NotPending
from baton.runtime.manager import BadPlan, Busy, NotFound
from tests.fakes import Call, FakeModels, lead, step, use


@asynccontextmanager
async def app(settings: Settings, script: Any) -> AsyncIterator[Container]:
    async with open_container(settings, models=FakeModels(script)) as container:  # type: ignore[arg-type]
        yield container


async def until(check: Callable[[], Any], seconds: float = 15) -> Any:
    for _ in range(int(seconds / 0.05)):
        if found := await check():
            return found
        await asyncio.sleep(0.05)
    raise AssertionError("기다리던 일이 일어나지 않았다")


async def status(app: Container, run_id: str) -> str:
    run = await app.runs.get(run_id)
    assert run is not None
    return run["status"]


async def reaches(app: Container, run_id: str, *wanted: str) -> None:
    async def check() -> bool:
        return await status(app, run_id) in wanted

    try:
        await until(check)
    except AssertionError:
        run = await app.runs.get(run_id)
        raise AssertionError(f"{wanted}가 되지 않았다: {run}") from None


def task_of(call: Call) -> str:
    return call.text.split("<your_step>")[-1]


def simple(call: Call) -> Any:
    """두 단계를 나란히 하고 보고한다."""
    if call.schema == "LeadReply":
        return lead(step("a"), step("b"))
    if call.schema == "Review":
        return {"accepted": True, "summary": "좋다", "steps": []}
    return "보고서" if "최종 답을 써라" in call.text else "결과"


async def test_records_everything(settings: Settings) -> None:
    async with app(settings, simple) as c:
        run_id = await c.manager.create("보고서를 써 줘", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None
        run = detail["run"]
        assert (run["status"], run["title"], run["report"]) == ("done", "제목", "보고서")
        assert [(s["id"], s["status"], s["output"]) for s in detail["steps"]] == [("a", "done", "결과"), ("b", "done", "결과")]
        assert detail["turns"][0]["report"] == "보고서"
        calls = await c.runs.calls(run_id)
        assert run["model_calls"] == len(calls) == 5  # 계획, 두 단계, 검토, 보고. 끝나는 기준이 없는 단계는 확인을 부르지 않는다
        assert run["input_tokens"] == 500
        assert [(x["node"], x["role"]) for x in calls] == [
            ("plan", "lead"),
            ("work", "writer"),
            ("work", "writer"),
            ("review", "reviewer"),
            ("report", "lead"),
        ]
        events = await c.runs.events(run_id)
        assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
        nodes = [e["data"]["name"] for e in events if e["kind"] == "node.started"]
        assert nodes == ["prepare", "plan", "confirm", "dispatch", "step", "step", "dispatch", "review", "report"]


async def test_parks_for_approval_and_survives_restart(settings: Settings) -> None:
    """계획 승인을 기다리며 멈춘다. 서버를 껐다 켠 뒤에 답해도 이어진다."""
    async with app(settings, simple) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="all"))
        await reaches(c, run_id, "waiting")
        assert c.manager.busy == 0  # 멈춰 있는 동안 자리를 차지하지 않는다

    async with app(settings, simple) as c:
        await c.manager.recover()
        assert await status(c, run_id) == "waiting"
        (waiting,) = await c.services.approvals.pending()
        assert waiting["kind"] == "plan"
        assert [s["id"] for s in waiting["detail"]["steps"]] == ["a", "b"]

        edited = [StepSpec(**{**step("a"), "role": "nobody"})]
        with pytest.raises(BadPlan, match="nobody"):
            await c.manager.decide(waiting["id"], Decision(action="edit", steps=edited))

        await c.manager.decide(waiting["id"], Decision(action="approve"))
        with pytest.raises(NotPending):
            await c.manager.decide(waiting["id"], Decision(action="approve"))
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "done"
        events = await c.runs.events(run_id)
        assert sum(e["kind"] == "approval.opened" for e in events) == 1  # 다시 켜도 두 번 묻지 않는다


async def test_tool_approval_resumes_inside_the_agent(settings: Settings) -> None:
    """단계 안의 도구가 승인을 기다리다 멈춰도, 그 전에 한 모델 호출을 되풀이하지 않는다."""
    thought = 0

    def script(call: Call) -> Any:
        nonlocal thought
        if call.schema == "LeadReply":
            return lead(step("one", role="developer"), step("two", role="developer"))
        if call.schema == "Review":
            return {"accepted": True, "summary": "", "steps": []}
        if "최종 답을 써라" in call.text:
            return "끝"
        if isinstance(call.last, ToolMessage):
            return call.last.text
        thought += 1
        return use("run_command", command="python -c \"print('hi')\"")

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="risky"))
        await reaches(c, run_id, "waiting")
        first, second = await c.services.approvals.pending()
        assert {first["step_id"], second["step_id"]} == {"one", "two"}

        await c.manager.decide(first["id"], Decision(action="reject", message="그건 하지 마"))
        await reaches(c, run_id, "waiting")
        assert [a["id"] for a in await c.services.approvals.pending()] == [second["id"]]

        await c.manager.decide(second["id"], Decision(action="approve"))
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None and detail["run"]["status"] == "done"
        outputs = {s["id"]: s["output"] for s in detail["steps"]}
        assert "그건 하지 마" in outputs[first["step_id"]]
        assert "hi" in outputs[second["step_id"]]
        assert thought == 2


async def test_always_allows_the_same_command(settings: Settings) -> None:
    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("one", role="developer"), step("two", role="developer", after=["one"]))
        if call.schema == "Review":
            return {"accepted": True, "summary": "", "steps": []}
        if "최종 답을 써라" in call.text:
            return "끝"
        return call.last.text if isinstance(call.last, ToolMessage) else use("run_command", command="python --help")

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="risky"))
        await reaches(c, run_id, "waiting")
        (only,) = await c.services.approvals.pending()
        await c.manager.decide(only["id"], Decision(action="approve", always=True))
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "done"


async def test_question_and_answer(settings: Settings) -> None:
    def script(call: Call) -> Any:
        if call.schema:
            return lead(step("w"))
        if isinstance(call.last, ToolMessage):
            return f"고른 색: {call.last.text}"
        return use("ask_user", question="무슨 색?", choices=["빨강", "파랑"])

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await reaches(c, run_id, "waiting")
        (question,) = await c.services.approvals.pending()
        assert (question["kind"], question["title"], question["detail"]["choices"]) == ("question", "무슨 색?", ["빨강", "파랑"])
        await c.manager.decide(question["id"], Decision(action="answer", message="파랑"))
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None and run["report"] == "고른 색: 파랑"


async def test_pause_and_resume(settings: Settings) -> None:
    calls: list[str] = []
    reached = asyncio.Event()

    async def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("w"))
        calls.append(call.last.type)
        if len(calls) == 1:
            reached.set()
            await asyncio.sleep(0.3)
            return use("write_file", path="a.txt", content="1")
        return "끝"

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await reached.wait()
        await c.manager.pause(run_id)
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "paused"
        assert len(calls) == 1  # 하던 호출까지만 하고 멈췄다
        await c.manager.resume(run_id)
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "done"
        assert calls == ["human", "tool"]  # 멈춘 곳부터 이어졌다


async def test_cancel_running_and_waiting(settings: Settings) -> None:
    started = asyncio.Event()

    async def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("w"))
        started.set()
        await asyncio.sleep(60)
        return "끝"

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await started.wait()
        await c.manager.cancel(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None
        assert (detail["run"]["status"], detail["steps"][0]["status"]) == ("cancelled", "cancelled")
        with pytest.raises(Busy):
            await c.manager.cancel(run_id)

        waiting = await c.manager.create("해 줘", RunOptions(approval="all"))
        await reaches(c, waiting, "waiting")
        await c.manager.cancel(waiting)
        assert await c.services.approvals.pending() == []
        await c.manager.resume(waiting)  # 취소한 것도 이어서 할 수 있고, 같은 승인을 다시 연다
        await reaches(c, waiting, "waiting")
        assert len(await c.services.approvals.pending()) == 1


async def test_shutdown_leaves_the_run_to_continue(settings: Settings) -> None:
    calls: list[str] = []
    reached = asyncio.Event()

    async def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("w"))
        calls.append(call.last.type)
        reached.set()
        await asyncio.sleep(0.1)
        return "끝" if isinstance(call.last, ToolMessage) else use("write_file", path="a.txt", content="1")

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await reached.wait()
    async with app(settings, script) as c:
        assert await status(c, run_id) == "running"
        await c.manager.recover()
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "done"
        assert calls == ["human", "tool"]


async def test_outage_then_resume_and_retry_failed_steps(settings: Settings) -> None:
    mode = "outage"

    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("a"), step("b"))
        if call.schema == "Review":
            return {"accepted": True, "summary": "", "steps": []}
        if "최종 답을 써라" in call.text:
            return "보고"
        if "[b]" in task_of(call):
            if mode == "outage":
                error = ModelConnectionError("끊김")
                error.is_retryable = False
                return error
            if mode == "broken":
                return ValueError("b가 망가짐")
        return "결과"

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None and run["status"] == "failed" and "연결하지 못했습니다" in run["error"]

        mode = "broken"
        await c.manager.resume(run_id)
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None and detail["run"]["status"] == "done"
        assert [s["status"] for s in detail["steps"]] == ["done", "failed"]

        assert detail["run"]["report"] and detail["turns"][0]["report"]

        mode = "outage"
        await c.manager.retry(run_id)
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None and detail["run"]["status"] == "failed"
        assert detail["run"]["report"] == "" and detail["turns"][0]["report"] == "", "다시 하는 동안 지난 보고가 남아 있으면 안 된다"

        mode = "fine"
        await c.manager.resume(run_id)
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None
        assert [s["status"] for s in detail["steps"]] == ["done", "done"]
        with pytest.raises(Busy):
            await c.manager.retry(run_id)


async def test_resumes_a_report_that_failed(settings: Settings) -> None:
    """단계가 모두 끝난 뒤 보고를 쓰다 끊겼으면, 단계는 그대로 두고 보고만 다시 쓴다."""
    down, worked = True, 0

    def script(call: Call) -> Any:
        nonlocal worked
        if "최종 답을 써라" in call.text and down:
            error = ModelConnectionError("끊김")
            error.is_retryable = False
            return error
        answer = simple(call)
        worked += answer == "결과"
        return answer

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "failed"
        down = False
        await c.manager.resume(run_id)
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None and (run["status"], run["report"], worked) == ("done", "보고서", 2)


async def test_resumes_when_every_step_failed(settings: Settings) -> None:
    broken = True

    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("w"))
        return ValueError("망가짐") if broken else "결과"

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None and run["status"] == "failed" and "망가짐" in run["error"]
        broken = False
        await c.manager.resume(run_id)
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None and (run["status"], run["report"]) == ("done", "결과")


async def test_follow_up_keeps_the_conversation(settings: Settings) -> None:
    def script(call: Call) -> Any:
        humans = [m.text for m in call.messages if m.type == "human"]
        if len(humans) == 1:
            return lead(answer="첫 답")
        assert "첫 답" in call.text
        return lead(answer=f"둘째 답 ({len(humans)})")

    async with app(settings, script) as c:
        run_id = await c.manager.create("첫 질문", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        await c.manager.send(run_id, "이어서 질문")
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None
        assert [(t["message"], t["report"]) for t in detail["turns"]] == [("첫 질문", "첫 답"), ("이어서 질문", "둘째 답 (2)")]


async def test_fork_from_a_checkpoint(settings: Settings) -> None:
    done = 0

    def script(call: Call) -> Any:
        nonlocal done
        answer = simple(call)
        done += answer == "결과"
        return answer

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        (c.manager.folder(run_id) / "note.txt").write_text("메모", "utf-8")
        points = await c.manager.checkpoints(run_id)
        assert [p["next"] for p in points] == [["report"], ["review"], ["dispatch"], ["step"], ["dispatch"], ["confirm"], ["plan"]]

        before_steps = next(p for p in points if p["phase"] == "confirm")
        new_id = await c.manager.fork(run_id, before_steps["id"])
        await c.manager.wait(new_id)
        assert done == 4  # 두 단계를 다시 했다
        detail = await c.runs.detail(new_id)
        assert detail is not None
        assert (detail["run"]["status"], detail["run"]["parent_id"], detail["run"]["report"]) == ("done", run_id, "보고서")
        assert (c.manager.folder(new_id) / "note.txt").read_text("utf-8") == "메모"

        before_report = points[0]
        third = await c.manager.fork(run_id, before_report["id"])
        await c.manager.wait(third)
        assert done == 4  # 보고만 다시 썼다
        assert [s["status"] for s in (await c.runs.detail(third) or {})["steps"]] == ["done", "done"]


async def test_budget_is_asked_once_and_remembered(settings: Settings) -> None:
    async with app(settings, simple) as c:
        await c.config.save({"prices": {"demo:fake": {"input": 1000, "output": 1000}}})  # 호출 하나에 $0.11
        run_id = await c.manager.create("해 줘", RunOptions(approval="none", budget_usd=0.1))
        await reaches(c, run_id, "waiting")
        (budget,) = await c.services.approvals.pending()
        assert budget["kind"] == "budget"
        await c.manager.decide(budget["id"], Decision(action="approve", limit=100))
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "done"

        stopped = await c.manager.create("해 줘", RunOptions(approval="none", budget_usd=0.1))
        await reaches(c, stopped, "waiting")
        (budget,) = await c.services.approvals.pending()
        await c.manager.decide(budget["id"], Decision(action="reject"))
        await c.manager.wait(stopped)
        run = await c.runs.get(stopped)
        assert run is not None and run["status"] == "failed" and "예산" in run["error"]
        await c.manager.resume(stopped)  # 마음을 바꿔 이어서 하면 다시 묻는다
        await reaches(c, stopped, "waiting")
        assert [a["kind"] for a in await c.services.approvals.pending()] == ["budget"]


async def test_steps_can_ask_the_same_thing_at_once(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """나란히 돌던 단계들이 한꺼번에 예산에 닿을 때."""
    opened: list[str] = []
    monkeypatch.setattr(approvals, "emit", lambda event, *_, **__: opened.append(event))
    async with app(settings, simple) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None
        context, _ = await c.manager.context(run)
        ask = c.services.approvals.ask
        with context.gate.busy():  # 아직 일하는 단계가 있어 자리에서 답을 기다린다
            asking = [asyncio.create_task(ask(context, key="budget:0", kind="budget", title="예산", detail={})) for _ in range(12)]
            [waiting] = await until(c.services.approvals.pending)
            await asyncio.sleep(0.3)
            await c.services.approvals.decide(waiting["id"], Decision(action="approve", limit=5))
            context.gate.answer(waiting["id"])
            assert [d.limit for d in await asyncio.gather(*asking)] == [5] * 12
        assert opened == ["approval.opened"]


async def test_following_misses_nothing(settings: Settings) -> None:
    async def script(call: Call) -> Any:
        await asyncio.sleep(0.05)
        return simple(call)

    async with app(settings, script) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))

        async def collect(after: int) -> list[dict[str, Any]]:
            found = []
            async for event in c.manager.follow(run_id, after):
                found.append(event)
                if event["kind"] == "run.status" and event["data"]["status"] == "done":
                    return found
            return found

        viewers = [asyncio.create_task(collect(0))]
        for _ in range(4):  # 도는 중간에 들어온 화면들
            await asyncio.sleep(0.07)
            viewers.append(asyncio.create_task(collect(0)))
        expected = None
        for seen in await asyncio.gather(*viewers):
            numbers = [e["seq"] for e in seen if "seq" in e]
            expected = expected or numbers
            assert numbers == expected == list(range(1, len(numbers) + 1))
        assert any(e["kind"] == "delta" for e in await viewers[0])


async def test_a_struggling_model_server_is_shown(settings: Settings) -> None:
    def script(call: Call) -> Any:
        return AIMessage(json.dumps(lead(answer="늦어서 미안"), ensure_ascii=False), additional_kwargs={"retries": 1})

    async with app(settings, script) as c:
        run_id = await c.manager.create("안녕", RunOptions(approval="none"))
        seen = []
        async with asyncio.timeout(15):
            async for event in c.manager.follow(run_id, 0):
                seen.append(event["kind"])
                if event["kind"] == "run.status" and event["data"]["status"] == "done":
                    break
        assert "retrying" in seen, "답이 늦는 까닭을 화면에 알린다"
        (call,) = await c.runs.calls(run_id)
        assert call["first_token_ms"] >= 250, "다시 부른다는 소식을 첫 글자로 세지 않는다"


async def test_deletes_all_traces(settings: Settings) -> None:
    async with app(settings, simple) as c:
        run_id = await c.manager.create("해 줘", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        assert c.manager.folder(run_id).exists()
        await c.manager.delete(run_id)
        assert not c.manager.folder(run_id).exists()
        assert await c.db.value("select count(*) from checkpoints where thread_id = %s", (run_id,)) == 0
        with pytest.raises(NotFound):
            await c.manager.delete(run_id)
