"""그래프의 흐름. 모델은 각본대로 답하고 나머지는 진짜다."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from langchain_core.exceptions import ModelAuthenticationError
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from baton.graph.build import build_graph
from baton.graph.lead import NothingDone, PlanFailed
from baton.graph.middleware import MAX_LIGHT_CALLS
from baton.runtime.approvals import Decision
from tests.fakes import Call, FakeApprovals, lead, make_context, step, use


async def run(script: Any, folder: Path, *, goal: str = "해 줘", **options: Any) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    context = make_context(script, folder, **options)
    graph = build_graph(InMemorySaver(), InMemoryStore())
    config = {"configurable": {"thread_id": context.run_id}, "max_concurrency": 4}
    events = []
    given = {"messages": [HumanMessage(goal)], "turn": 1}
    async for part in graph.astream(given, config, context=context, stream_mode=["custom"], subgraphs=True, version="v2"):
        events.append(part["data"])
    return (await graph.aget_state(config)).values, events, context


def kinds(events: list[dict[str, Any]]) -> list[str]:
    return [e["kind"] + (f":{e['step_id']}" if e["step_id"] else "") for e in events]


async def test_direct_answer(tmp_path: Path) -> None:
    state, events, _ = await run(lambda call: lead(answer="바로 답"), tmp_path)
    assert state["report"] == "바로 답"
    assert kinds(events) == ["report.ready"]


async def test_plan_runs_in_parallel_then_reports(tmp_path: Path) -> None:
    running, peak = 0, 0

    async def slow(call: Call) -> str:
        nonlocal running, peak
        running, peak = running + 1, max(peak, running + 1)
        await asyncio.sleep(0.1)
        running -= 1
        return "결과"

    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("a"), step("b"), step("c", after=["a", "b"]))
        if call.schema == "Review":
            return {"accepted": True, "summary": "좋다", "steps": []}
        if "최종 답을 써라" in call.text:
            return "보고서"
        if "[c]" in call.last.text.split("<your_step>")[-1]:
            assert call.text.count("결과") >= 2  # 앞 단계의 결과를 받았다
            return "끝"
        return slow(call)

    state, events, _ = await run(script, tmp_path)
    assert peak == 2
    assert state["report"] == "보고서"
    assert {k: s["status"] for k, s in state["steps"].items()} == {"a": "done", "b": "done", "c": "done"}
    names = kinds(events)
    assert names.index("step.started:c") > max(names.index("step.finished:a"), names.index("step.finished:b"))
    assert names[-1] == "report.ready"


async def test_missing_file_is_sent_back_and_fixed(tmp_path: Path) -> None:
    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("w", outputs=["out.json"]))
        if isinstance(call.last, ToolMessage):
            return "만들었다"
        if "고칠 점" in call.last.text:
            assert "파일이 없습니다" in call.last.text
            return use("write_file", path="out.json", content='{"a": 1}')
        return "다 했다(거짓말)"

    state, events, context = await run(script, tmp_path)
    assert context.workspace.read_text("out.json") == '{"a": 1}'
    assert state["steps"]["w"]["status"] == "done"
    assert state["report"] == "만들었다"  # 한 단계면 그 결과가 곧 보고다
    assert "check.failed:w" in kinds(events)


async def test_failed_step_skips_dependants_but_others_go_on(tmp_path: Path) -> None:
    def script(call: Call) -> Any:
        task = call.text.split("<your_step>")[-1]
        if call.schema == "LeadReply":
            return lead(step("bad"), step("good"), step("child", after=["bad"]))
        if call.schema == "Review":
            return {"accepted": True, "summary": "", "steps": []}
        if "최종 답을 써라" in call.text:
            return "일부만 됐다"
        return ValueError("망가짐") if "[bad]" in task else "좋다"

    state, _, _ = await run(script, tmp_path)
    assert {k: s["status"] for k, s in state["steps"].items()} == {"bad": "failed", "good": "done", "child": "skipped"}
    assert state["steps"]["bad"]["error"] == "망가짐"
    assert state["report"] == "일부만 됐다"


async def test_single_failed_step_has_nothing_to_report(tmp_path: Path) -> None:
    with pytest.raises(NothingDone, match="망가짐"):
        await run(lambda c: lead(step("x")) if c.schema else ValueError("망가짐"), tmp_path)


async def test_unusable_model_stops_the_run_and_resumes(tmp_path: Path) -> None:
    """로그인이 풀린 것은 단계 탓이 아니다. 작업을 멈췄다가 고친 뒤 이어서 하면 끝난 단계는 다시 하지 않는다."""
    broken, done = True, 0

    async def script(call: Call) -> Any:
        nonlocal done
        task = call.text.split("<your_step>")[-1]
        if call.schema == "LeadReply":
            return lead(step("a"), step("b"))
        if call.schema == "Review":
            return {"accepted": True, "summary": "", "steps": []}
        if "최종 답을 써라" in call.text:
            return "끝"
        if "[a]" in task:
            done += 1
            return "a 결과"
        await asyncio.sleep(0.2)
        return ModelAuthenticationError("로그인 필요") if broken else "b 결과"

    context = make_context(script, tmp_path)
    graph = build_graph(InMemorySaver(), InMemoryStore())
    config = {"configurable": {"thread_id": "t"}}
    with pytest.raises(ModelAuthenticationError):
        await graph.ainvoke({"messages": [HumanMessage("해 줘")], "turn": 1}, config, context=context)
    broken = False
    state = await graph.ainvoke(None, config, context=context)
    assert state["report"] == "끝"
    assert done == 1


async def test_bad_plan_is_revised(tmp_path: Path) -> None:
    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("a", role="nobody")) if "고칠 점" not in call.text else lead(step("a"))
        return "결과"

    state, events, _ = await run(script, tmp_path)
    assert state["report"] == "결과"
    assert kinds(events).count("plan.ready") == 1

    with pytest.raises(PlanFailed, match="nobody"):
        await run(lambda c: lead(step("a", role="nobody")), tmp_path)


async def test_user_can_edit_or_send_back_the_plan(tmp_path: Path) -> None:
    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("second")) if "더 짧게" in call.text else lead(step("first"))
        return f"결과: {call.text.split('<your_step>')[-1]}"

    approvals = FakeApprovals({"plan": Decision(action="reject", message="더 짧게")})
    state, _, _ = await run(script, tmp_path, approval="all", approvals=approvals)
    assert list(state["steps"]) == ["second"]
    assert len(approvals.asked) == 2

    from baton.domain.plan import StepSpec

    edited = StepSpec(**{**step("first"), "instruction": "고친 지시"})
    approvals = FakeApprovals({"plan": Decision(action="edit", steps=[edited])})
    state, _, _ = await run(script, tmp_path, approval="all", approvals=approvals)
    assert "고친 지시" in state["report"]


async def test_review_adds_a_fix_step_once(tmp_path: Path) -> None:
    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("a"), step("b"))
        if call.schema == "Review":
            return {"accepted": False, "summary": "c가 빠졌다", "steps": [step("a")]}  # 이미 있는 id
        return "보고" if "최종 답을 써라" in call.text else "결과"

    state, _, _ = await run(script, tmp_path)
    assert list(state["steps"]) == ["a", "b", "a_2"]
    assert state["rounds"] == 2
    assert state["report"] == "보고"


async def test_privacy_hides_from_model_but_not_from_files(tmp_path: Path) -> None:
    seen: list[str] = []

    def script(call: Call) -> Any:
        seen.append(call.text)
        if call.schema == "LeadReply":
            return lead(step("w", role="developer", outputs=["card.txt"]))
        if isinstance(call.last, ToolMessage):
            return "연락처 [PHONE_1]을 적었다"
        return use("write_file", path="card.txt", content="전화 [PHONE_1]")

    state, _, context = await run(script, tmp_path, goal="내 번호 010-9876-5432로 명함을 만들어 줘")
    assert not any("9876" in text for text in seen)
    assert context.workspace.read_text("card.txt") == "전화 010-9876-5432"
    assert context.vault.unmask(state["report"]) == "연락처 010-9876-5432을 적었다"


async def test_rejected_command_is_not_run(tmp_path: Path) -> None:
    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("d", role="developer"))
        if isinstance(call.last, ToolMessage):
            assert "허락하지 않았다" in call.last.text and "하지 마" in call.last.text
            return "하지 않았다"
        return use("run_command", command="python -c \"open('made.txt', 'w')\"")

    approvals = FakeApprovals({"tool": Decision(action="reject", message="하지 마")})
    state, events, context = await run(script, tmp_path, approval="risky", approvals=approvals)
    assert state["report"] == "하지 않았다"
    assert not context.workspace.exists("made.txt")
    assert "tool.started:d" not in kinds(events)


async def test_waiting_for_one_step_does_not_block_another(tmp_path: Path) -> None:
    """승인을 기다리는 단계가 있어도 다른 단계는 계속 움직이고, 도구 기록이 남는다."""

    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("cmd", role="developer"), step("quick"))
        if call.schema == "Review":
            return {"accepted": True, "summary": "", "steps": []}
        if "최종 답을 써라" in call.text:
            return "끝"
        if "[cmd]" in call.text.split("<your_step>")[-1] and not isinstance(call.last, ToolMessage):
            return use("run_command", "실행해 본다", command="python -c \"print('hello')\"")
        return call.last.text

    started = time.monotonic()
    state, events, _ = await run(script, tmp_path, approval="risky")
    assert "hello" in state["steps"]["cmd"]["output"]
    done = next(e for e in events if e["kind"] == "tool.finished")
    assert done["data"]["ok"] and "[종료 코드 0]" in done["data"]["output"]
    assert any(e["kind"] == "message" and e["data"]["text"] == "실행해 본다" for e in events)
    assert time.monotonic() - started < 15


async def test_an_endless_loop_does_not_take_the_run_down(tmp_path: Path) -> None:
    """거의 생각하지 않게 한 모델은 도구만 되풀이해 부를 때가 있다. 확인은 도구 없이 다시 물어 답을 받고, 일은 그 단계만 실패한다."""
    checks: list[int] = []

    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("a", done_when="됐다"))
        if call.schema == "StepCheck":
            checks.append(len(call.tools))
            return use("list_files") if call.tools else {"problems": []}
        return "결과"

    state, events, _ = await run(script, tmp_path)
    assert state["steps"]["a"]["status"] == "done" and state["report"] == "결과"
    assert checks == [3] * MAX_LIGHT_CALLS + [0]
    assert "notice:a" not in kinds(events), "확인을 건너뛴 것이 아니다"

    with pytest.raises(NothingDone, match="되풀이해 멈췄습니다"):
        await run(lambda call: lead(step("a")) if call.schema else use("list_files"), tmp_path)


async def test_backup_model_takes_over_only_when_the_model_fails(tmp_path: Path) -> None:
    def expired(call: Call) -> Any:
        return ModelAuthenticationError("로그인이 풀렸다")

    state, _, _ = await run(expired, tmp_path, backup=lambda call: lead(answer="대신 답"))
    assert state["report"] == "대신 답"

    def bug(call: Call) -> Any:
        return KeyError("우리 코드의 버그")

    with pytest.raises(KeyError):
        await run(bug, tmp_path, backup=lambda call: lead(answer="가려진다"))


async def test_a_level_belongs_to_the_model_it_was_chosen_for(tmp_path: Path) -> None:
    saved = {"demo:fake": "low", "demo:backup": "max"}
    for chosen, used in {"": "low", "high": "high"}.items():
        script = lambda call: lead(answer="답")  # noqa: E731
        _, _, context = await run(script, tmp_path / used, backup=script, effort=chosen, levels={"efforts": saved})
        asked = set(context.services.models.asked)
        assert asked == {("demo:fake", used, False), ("demo:backup", "max", False), ("demo:fake", "", True)}

    # 가벼운 일을 할 때와 대신 쓸 때의 정도는 같은 모델이어도 따로 정한다
    own = {"efforts": saved, "light_effort": "none", "fallback_efforts": {"demo:backup": "medium"}}
    _, _, context = await run(script, tmp_path, backup=script, levels=own)
    assert set(context.services.models.asked) == {
        ("demo:fake", "low", False),
        ("demo:backup", "medium", False),
        ("demo:fake", "none", True),
    }
