"""총괄과 검토의 노드: 준비, 계획, 확인, 전체 검토, 보고."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END
from langgraph.runtime import Runtime

from baton.context import RunContext, emit
from baton.domain.plan import LeadReply, Review, StepSpec, arrange
from baton.domain.roles import LEAD, REVIEWER, STAFF, Agent
from baton.graph import prompts
from baton.graph.agents import run_agent
from baton.graph.state import State, Step
from baton.procs import programs
from baton.tools.people import MEMORY

MAX_TRIES = 3  # 실행할 수 없는 계획을 고쳐 보는 횟수
MAX_ROUNDS = 2  # 전체 검토를 하는 횟수. 마지막 검토에서는 단계를 더하지 않는다
WEEKDAYS = "월화수목금토일"


class PlanFailed(RuntimeError):
    """실행할 수 있는 계획을 세우지 못했다."""


class NothingDone(RuntimeError):
    """보고할 결과가 없다."""


def this_turn(state: State | Mapping[str, Any]) -> dict[str, Step]:
    """이번 요청의 단계들."""
    return {key: s for key, s in state.get("steps", {}).items() if s["turn"] == state["turn"]}


def asked(state: State) -> str:
    """이번 요청. 실패한 단계만 다시 할 때는 요청 뒤에 이미 보고가 붙어 있을 수 있다."""
    return next(m.text for m in reversed(state["messages"]) if isinstance(m, HumanMessage))


def staff(agents: Mapping[str, Agent]) -> list[Agent]:
    """계획에서 단계를 맡길 수 있는 팀원."""
    return [a for a in agents.values() if a.enabled and a.id not in STAFF]


def _pending(steps: list[StepSpec], turn: int) -> dict[str, Step]:
    return {s.id: {**s.model_dump(), "turn": turn, "status": "pending"} for s in steps}


async def prepare(state: State, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """모든 에이전트가 함께 볼 배경을 모은다. 도구로 다시 찾지 않아도 되는 것만 짧게 넣는다."""
    context = runtime.context
    now = datetime.now().astimezone()
    parts = [f"오늘: {now:%Y-%m-%d} ({WEEKDAYS[now.weekday()]})", await asyncio.to_thread(programs)]
    if runtime.store and (saved := await runtime.store.asearch(MEMORY, limit=40)):
        parts.append("전에 기억해 둔 것:\n" + "\n".join(f"- {item.value['text']}" for item in saved))
    if files := await asyncio.to_thread(context.workspace.files, ".", 80):
        parts.append("작업 폴더에 있는 파일:\n" + "\n".join(f"- {f.path}" for f in files))
    if context.options.knowledge and (titles := await context.services.knowledge.titles(40)):
        parts.append("등록된 문서(search_knowledge로 찾는다):\n" + "\n".join(f"- {t}" for t in titles))
    return {
        "brief": "\n\n".join(parts),
        "draft": {},
        "tries": 0,
        "feedback": "",
        "refused": 0,
        "rounds": 0,
        "review": "",
        "report": "",
        "phase": "prepare",
    }


async def plan(state: State, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """총괄이 바로 답하거나 계획을 세운다. 실행할 수 없는 계획이면 문제를 알려 주고 다시 세우게 한다."""
    context = runtime.context
    lead, members = context.agents[LEAD], staff(context.agents)
    *history, last = state["messages"]
    messages = [*history, HumanMessage(prompts.request(last.text, state["brief"]))]
    if state["feedback"]:
        messages += [AIMessage(prompts.draft_json(state["draft"])), HumanMessage(prompts.revise(state["feedback"]))]
    result = await run_agent(context, lead, messages, prompt=prompts.system(lead, prompts.team(members)), schema=LeadReply, show="draft")
    reply: LeadReply = result["structured_response"]

    if not reply.steps:
        emit("report.ready", title=reply.title, report=reply.answer)
        return {"messages": [AIMessage(reply.answer)], "report": reply.answer, "draft": {}, "feedback": "", "phase": "plan"}

    steps, problems = arrange(reply.steps, {a.id for a in members}, taken=state.get("steps", {}))
    draft = {"title": reply.title, "summary": reply.summary, "steps": [s.model_dump() for s in steps]}
    tries = state["tries"] + 1
    if problems and tries >= MAX_TRIES:
        raise PlanFailed("실행할 수 있는 계획을 세우지 못했습니다.\n" + "\n".join(problems))
    if not problems:
        emit("plan.ready", turn=state["turn"], **draft)
    return {"draft": draft, "tries": tries, "feedback": "\n".join(problems), "phase": "plan"}


def after_plan(state: State) -> str:
    if state["report"]:
        return END
    return "plan" if state["feedback"] else "confirm"


async def confirm(state: State, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """사용자가 계획을 확인한다. 자동 승인이면 그대로 지나간다."""
    context, draft, turn = runtime.context, state["draft"], state["turn"]
    steps = [StepSpec(**s) for s in draft["steps"]]
    if context.options.approval == "all":
        # 되돌려 보내고 다시 받은 계획은 새 요청이다. 같은 key를 쓰면 앞에서 한 거절이 새 계획에도 그대로 쓰인다.
        key = f"plan:{turn}:{state['refused']}"
        decision = await context.services.approvals.ask(
            context, key=key, kind="plan", title=draft["title"], detail=context.vault.unmask_all(draft)
        )
        if decision.action == "reject":
            why = decision.message or "사용자가 이 계획을 원하지 않는다. 다른 방법으로 다시 세워라."
            return {"feedback": why, "refused": state["refused"] + 1, "tries": 0, "phase": "confirm"}
        if decision.steps:
            steps, _ = arrange(decision.steps, {a.id for a in staff(context.agents)}, taken=state.get("steps", {}))
            draft = {**draft, "steps": [s.model_dump() for s in steps]}
            emit("plan.ready", turn=turn, **draft)
    return {"steps": _pending(steps, turn), "draft": draft, "feedback": "", "phase": "confirm"}


def after_confirm(state: State) -> str:
    return "plan" if state["feedback"] else "dispatch"


async def review(state: State, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """모든 단계가 끝난 뒤 전체를 본다. 부족하면 고칠 단계를 더해 되돌려 보낸다."""
    context, steps = runtime.context, this_turn(state)
    if not context.options.review or len(steps) < 2 or state["rounds"] >= MAX_ROUNDS:
        return {"phase": "review"}
    reviewer = context.agents[REVIEWER]
    request = f"{_everything(state)}\n\n{prompts.REVIEW}\n\n{prompts.team(staff(context.agents))}"
    result = await run_agent(context, reviewer, [HumanMessage(request)], prompt=prompts.system(reviewer), schema=Review)
    verdict: Review = result["structured_response"]
    rounds, added = state["rounds"] + 1, []
    if not verdict.accepted and rounds < MAX_ROUNDS:
        fixes, problems = arrange(verdict.steps, {a.id for a in staff(context.agents)}, taken=state["steps"])
        added = [] if problems else fixes
    emit("review.finished", accepted=verdict.accepted, summary=verdict.summary, steps=[s.model_dump() for s in added], turn=state["turn"])
    return {"review": verdict.summary, "rounds": rounds, "steps": _pending(added, state["turn"]), "phase": "review"}


def after_review(state: State) -> str:
    return "dispatch" if any(s["status"] == "pending" for s in this_turn(state).values()) else "report"


async def report(state: State, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """사용자에게 할 최종 답. 단계가 하나뿐이면 그 결과가 곧 답이다."""
    context, steps = runtime.context, list(this_turn(state).values())
    if not any(s["status"] == "done" for s in steps):
        raise NothingDone("\n".join(f"{s['title']}: {s['error']}" for s in steps if s.get("error")) or "끝낸 단계가 없습니다")
    if len(steps) == 1:
        text = steps[0]["output"]
    else:
        lead = context.agents[LEAD]
        opinion = f"\n\n<review>\n{state['review']}\n</review>" if state["review"] else ""
        request = f"{_everything(state)}{opinion}\n\n{prompts.REPORT}"
        result = await run_agent(context, lead, [HumanMessage(request)], prompt=prompts.system(lead), tools=(), show="text")
        text = result["messages"][-1].text
    emit("report.ready", report=text)
    return {"report": text, "messages": [AIMessage(text)], "phase": "report"}


def _everything(state: State) -> str:
    steps, draft = list(this_turn(state).values()), state["draft"]
    outline = prompts.outline(draft["title"], draft["summary"], steps)
    return prompts.whole(asked(state), state["brief"], outline, steps)
