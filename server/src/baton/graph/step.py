"""단계 하나를 맡는 하위 그래프: 일한다 → 확인한다 → 부족하면 같은 대화에서 고친다."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from langchain.agents.structured_output import StructuredOutputError
from langchain_core.exceptions import ModelError
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from baton.context import RunContext, emit
from baton.domain.plan import StepCheck
from baton.domain.roles import REVIEWER
from baton.graph import prompts
from baton.graph.agents import run_agent
from baton.graph.middleware import BudgetReached
from baton.graph.state import Step, StepInput, StepOutput, StepState
from baton.llm.errors import outage
from baton.workspace import Workspace, WorkspaceError

MAX_ATTEMPTS = 3


async def work(state: StepState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """맡은 에이전트가 도구를 쓰며 일한다. 고칠 점이 있으면 하던 대화에 이어서 고친다."""
    step, attempt = state["step"], state.get("attempt", 0) + 1
    context = runtime.context.for_step(step["id"])
    agent = context.agents[step["role"]]
    emit("step.started", step["id"], attempt=attempt, model=agent.model or context.model)
    if problems := state.get("problems"):
        messages = [*state["messages"], HumanMessage(prompts.fix(problems))]
    else:
        messages = [HumanMessage(prompts.step_task(state))]
    try:
        result = await run_agent(context, agent, messages, prompt=prompts.system(agent, prompts.WORKER), show="text")
    except Exception as error:
        if isinstance(error, GraphBubbleUp | BudgetReached) or outage(error):
            raise  # 단계 탓이 아니다. 작업을 멈춰 두면 나중에 이 단계부터 이어서 할 수 있다
        return _finish(step, "failed", error=str(error) or type(error).__name__)
    answer = result["messages"][-1]
    emit("message", step["id"], id=answer.id, text=answer.text)
    return {"messages": result["messages"], "attempt": attempt}


async def verify(state: StepState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """말이 아니라 결과를 본다. 파일은 코드로 확인하고, 끝나는 기준은 가벼운 모델로 확인한다."""
    step, output = state["step"], state["messages"][-1].text
    context = runtime.context.for_step(step["id"])
    emit("check.started", step["id"], attempt=state["attempt"])
    broken = await asyncio.to_thread(check_files, context.workspace, step["outputs"])
    problems = broken or await _judge(context, step, state["messages"])
    if problems:
        emit("check.failed", step["id"], attempt=state["attempt"], problems=problems)
        if state["attempt"] < MAX_ATTEMPTS:
            return {"problems": problems}
    # 기준에 조금 못 미친 결과는 버리지 않고, 남은 문제를 적어 검토와 보고에 넘긴다
    return _finish(step, "failed" if broken else "done", output=output, error="\n".join(broken), problems=problems)


def _finish(step: Step, status: str, *, output: str = "", error: str = "", problems: list[str] | None = None) -> dict[str, Any]:
    result = {"status": status, "output": output, "error": error, "problems": problems or []}
    emit("step.finished", step["id"], **result)
    return {"steps": {step["id"]: result}, "phase": "step"}


def check_files(workspace: Workspace, paths: list[str]) -> list[str]:
    """만들기로 한 파일이 있고 열리는지."""
    problems = []
    for path in paths:
        try:
            data = workspace.read_bytes(path)
            if not data.strip():
                problems.append(f"`{path}`가 비어 있다")
            elif path.endswith(".json"):
                json.loads(data)
            elif path.endswith(".py"):
                compile(data, path, "exec")
        except WorkspaceError as error:
            problems.append(str(error))
        except (SyntaxError, ValueError) as error:
            problems.append(f"`{path}`의 문법이 잘못됐다: {error}")
    return problems


async def _judge(context: RunContext, step: Step, messages: list[AnyMessage]) -> list[str]:
    if not context.options.review or not step["done_when"]:
        return []
    files = await asyncio.to_thread(_excerpts, context.workspace, step["outputs"])
    reviewer = context.agents[REVIEWER]
    request = HumanMessage(prompts.check(step, messages[-1].text, files, _commands(messages)))
    try:
        result = await run_agent(
            context, reviewer, [request], prompt=prompts.system(reviewer), schema=StepCheck, tools=("read",), light=True
        )
    except (ModelError, StructuredOutputError) as error:
        emit("notice", step["id"], level="warning", text=f"결과 확인을 건너뛰었습니다: {error}")
        return []
    check: StepCheck = result["structured_response"]
    return check.problems


def _commands(messages: list[AnyMessage], last: int = 8) -> str:
    """단계에서 실행한 명령과 그 결과. 확인하는 모델은 명령을 실행할 수 없으므로 이것이 실행해 봤다는 근거가 된다."""
    asked = {c["id"]: str(c["args"].get("command", "")) for m in messages if isinstance(m, AIMessage) for c in m.tool_calls}
    ran = [(asked[m.tool_call_id], m.text) for m in messages if isinstance(m, ToolMessage) and m.name == "run_command"]
    return "\n\n".join(f"$ {command[:500]}\n{output[-1500:]}" for command, output in ran[-last:])


def _excerpts(workspace: Workspace, paths: list[str], limit: int = 12_000) -> str:
    parts = []
    for path in paths:
        try:
            text = workspace.read_text(path)
        except WorkspaceError as error:
            text = f"({error})"
        cut = f"\n… (전체 {len(text):,}자 중 앞부분. 나머지는 read_file로 읽는다)" if len(text) > limit else ""
        parts.append(f'<file path="{path}">\n{text[:limit]}{cut}\n</file>')
    return "\n".join(parts)


def build_step() -> CompiledStateGraph[StepState, RunContext, StepInput, StepOutput]:
    graph = StateGraph(StepState, context_schema=RunContext, input_schema=StepInput, output_schema=StepOutput)
    graph.add_node("work", work)
    graph.add_node("verify", verify)
    graph.add_edge(START, "work")
    graph.add_conditional_edges("work", lambda state: END if state.get("steps") else "verify", ["verify", END])
    graph.add_conditional_edges("verify", lambda state: END if state.get("steps") else "work", ["work", END])
    return graph.compile(name="step")
