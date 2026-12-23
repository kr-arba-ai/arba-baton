"""전체 그래프.

    prepare → plan ⇄ confirm → dispatch ⇉ step × N → dispatch → … → review → report

`dispatch`는 시작할 수 있는 단계를 모두 `Send`로 띄운다. 단계가 모두 끝나면 다시 `dispatch`로 돌아와 다음 단계를 띄운다.
"""

from __future__ import annotations

from typing import Any, cast

from langchain.agents.structured_output import StructuredOutputError
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.store.base import BaseStore
from langgraph.types import RetryPolicy, Send

from baton.context import RunContext, emit
from baton.domain.plan import next_steps
from baton.graph import prompts
from baton.graph.lead import after_confirm, after_plan, after_review, asked, confirm, plan, prepare, report, review, this_turn
from baton.graph.state import State, StepInput
from baton.graph.step import build_step

type Graph = CompiledStateGraph[State, RunContext, State, State]


def dispatch(state: State) -> dict[str, Any]:
    """앞 단계가 실패해 할 수 없게 된 단계를 건너뛴다."""
    _, skipped = next_steps(this_turn(state))
    for step_id in skipped:
        emit("step.finished", step_id, status="skipped", output="", error="앞 단계가 끝나지 않아 건너뜀", problems=[])
    return {"steps": {key: {"status": "skipped", "error": "앞 단계가 끝나지 않아 건너뜀"} for key in skipped}, "phase": "dispatch"}


def fan_out(state: State) -> list[Send] | str:
    steps = this_turn(state)
    ready, _ = next_steps(steps)
    if not ready:
        return "review"
    draft = state["draft"]
    shared: dict[str, Any] = {
        "request": asked(state),
        "brief": state["brief"],
        "outline": prompts.outline(draft["title"], draft["summary"], list(steps.values())),
        "earlier": [s for s in steps.values() if s["status"] in ("done", "failed")],
    }
    return [Send("step", cast(StepInput, {"step": steps[key], **shared})) for key in ready]


def build_graph(checkpointer: BaseCheckpointSaver[Any] | None = None, store: BaseStore | None = None) -> Graph:
    # 모델이 정해진 형식을 어겼을 때만 노드를 다시 돌린다. 연결 오류는 ModelRetryMiddleware가 이미 다시 해 보았다.
    again = RetryPolicy(max_attempts=2, retry_on=StructuredOutputError)
    graph = StateGraph(State, context_schema=RunContext)
    graph.add_node("prepare", prepare)
    graph.add_node("plan", plan, retry_policy=again)
    graph.add_node("confirm", confirm)
    graph.add_node("dispatch", dispatch)
    graph.add_node("step", build_step())
    graph.add_node("review", review, retry_policy=again)
    graph.add_node("report", report)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "plan")
    graph.add_conditional_edges("plan", after_plan, ["plan", "confirm", END])
    graph.add_conditional_edges("confirm", after_confirm, ["plan", "dispatch"])
    graph.add_conditional_edges("dispatch", fan_out, ["step", "review"])
    graph.add_edge("step", "dispatch")
    graph.add_conditional_edges("review", after_review, ["dispatch", "report"])
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer, store=store, name="baton")
