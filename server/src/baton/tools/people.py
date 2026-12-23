"""사용자와 관련된 도구: 질문하기, 기억하기."""

import uuid
from datetime import UTC, datetime

from langchain.tools import tool

from baton.context import RunContext, Tool, emit

MEMORY = ("memories",)  # LangGraph Store에서 장기 기억이 놓이는 이름 공간


@tool(parse_docstring=True)
async def ask_user(question: str, runtime: Tool, choices: list[str] | None = None) -> str:
    """사용자에게 묻고 답을 기다린다. 답에 따라 결과가 크게 달라지고, 파일이나 자료에서 알아낼 수 없을 때만 쓴다.

    Args:
        question: 물을 내용. 이 질문만 보고도 답할 수 있게 적는다
        choices: 고를 수 있는 답 2~4개. 자유롭게 답하게 하려면 비운다
    """
    context: RunContext = runtime.context
    decision = await context.services.approvals.ask(
        context,
        key=f"question:{runtime.tool_call_id}",
        kind="question",
        title=context.vault.unmask(question),
        detail={"choices": context.vault.unmask_all(choices or [])},
    )
    return decision.message or "사용자가 답하지 않고 넘어갔다. 스스로 판단해 진행하라"


@tool(parse_docstring=True)
async def remember(fact: str, runtime: Tool) -> str:
    """앞으로의 다른 작업에서도 쓸모 있는 사실을 기억한다. 사용자의 취향, 늘 지켜야 할 조건 같은 것만 짧게 적는다.

    Args:
        fact: 기억할 사실 한 문장
    """
    assert runtime.store is not None
    context: RunContext = runtime.context
    text = context.vault.unmask(fact.strip())[:500]
    known = {item.value.get("text"): item for item in await runtime.store.asearch(MEMORY, limit=200)}
    if text in known:
        return "이미 기억하고 있다"
    value = {"text": text, "run_id": context.run_id, "at": datetime.now(UTC).isoformat()}
    await runtime.store.aput(MEMORY, uuid.uuid4().hex[:12], value)
    emit("memory", context.step_id, text=text)
    return "기억했다"
