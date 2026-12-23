"""지식에 묻기: 등록한 문서에서 찾아 근거를 달아 답한다.

    search → answer

먼저 코드가 찾아서 건네고, 모자라면 모델이 다른 낱말로 더 찾는다. 답에 달린 번호가 실제로 건넨 조각인지는 코드가 확인한다.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.runtime import Runtime

from baton.context import RunContext, emit
from baton.domain.roles import LIBRARIAN
from baton.domain.wiki import cite, renumber
from baton.graph import prompts
from baton.graph.agents import run_agent
from baton.graph.brief import remembered, today
from baton.graph.state import Phase
from baton.knowledge.shelf import Shelf

PASSAGES, PAGES = 8, 2  # 묻자마자 찾아서 건네는 문서 조각과 위키 글의 수
EMPTY = "등록한 문서가 없습니다. **지식** 화면에서 문서를 등록하면 그 내용으로 답합니다."


class NoAnswer(RuntimeError):
    """모델이 답을 쓰지 않고 끝냈다."""


class AskState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    turn: int
    shelf: list[dict[str, Any]]  # 건넨 조각들. 차례가 곧 번호다
    found: str  # 모델에게 보여 줄 모양
    sources: list[dict[str, Any]]  # 마지막 답에 단 근거. 이어서 묻는 말은 이것을 두고 하는 말일 때가 많다
    report: str
    phase: Phase


async def search(state: AskState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """질문과 가까운 문서 조각과 위키 글을 찾는다. 모델을 부르지 않는다."""
    knowledge, wiki = runtime.context.services.knowledge, runtime.context.services.wiki
    asked = [m.text for m in state["messages"] if isinstance(m, HumanMessage)]
    question = asked[-1]
    if not await knowledge.titles(1) and not await wiki.index(1):
        emit("report.ready", report=EMPTY, sources=[])
        return {"report": EMPTY, "messages": [AIMessage(EMPTY)], "sources": [], "phase": "search"}

    shelf, parts = Shelf(), []
    for page in await wiki.search(question, PAGES):
        parts.append(shelf.page(page))
    # "그럼 신청은?"처럼 짧게 이어 묻는 말만으로는 무엇을 찾을지 알 수 없다. 앞의 질문과 이어서 한 번 더 찾는다
    rows = [{**d.metadata, "content": d.page_content} for d in await knowledge.as_retriever(k=PASSAGES).ainvoke(question)]
    if len(asked) > 1:
        more = await knowledge.as_retriever(k=PASSAGES // 2).ainvoke(f"{asked[-2]}\n{question}")
        rows += [*state.get("sources", []), *({**d.metadata, "content": d.page_content} for d in more)]
    seen = set()
    for row in rows:
        if (n := shelf.put(row)) not in seen:
            seen.add(n)
            parts.append(shelf.passage(row))
    emit("ask.found", passages=len(seen), pages=len(parts) - len(seen))
    return {"shelf": shelf.rows, "found": "\n".join(parts), "report": "", "phase": "search"}


async def answer(state: AskState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    shelf = Shelf(state["shelf"])
    context = replace(runtime.context, shelf=shelf)
    *history, last = state["messages"]
    # 앞의 답에 달린 번호는 그때의 조각을 가리킨다. 이번 번호와 헷갈리지 않게 뺀다
    before = [AIMessage(cite(m.text, lambda _: [])) if isinstance(m, AIMessage) else m for m in history]
    background = [today(), *await remembered(runtime.store)]
    if not state["shelf"]:
        background.append("등록된 문서:\n" + "\n".join(f"- {t}" for t in await context.services.knowledge.titles(60)))
    request = HumanMessage(prompts.ask(last.text, state["found"], "\n\n".join(background)))
    result = await run_agent(context, LIBRARIAN, [*before, request], prompt=prompts.system(LIBRARIAN), show="text")
    text, order = renumber(result["messages"][-1].text.strip(), range(1, len(shelf.rows) + 1))
    if not text:
        raise NoAnswer("모델이 빈 답을 냈습니다. 다시 해 보거나 다른 모델로 물어보세요.")
    sources = [{"n": i, **shelf.rows[n - 1]} for i, n in enumerate(order, 1)]
    emit("report.ready", report=text, sources=sources)
    return {"report": text, "sources": sources, "messages": [AIMessage(text)], "phase": "answer"}


def build_ask_graph(checkpointer: BaseCheckpointSaver[Any] | None = None, store: Any = None) -> Any:
    graph = StateGraph(AskState, context_schema=RunContext)
    graph.add_node("search", search)
    graph.add_node("answer", answer)
    graph.add_edge(START, "search")
    graph.add_conditional_edges("search", lambda state: END if state["report"] else "answer", ["answer", END])
    graph.add_edge("answer", END)
    return graph.compile(checkpointer=checkpointer, store=store, name="ask")
