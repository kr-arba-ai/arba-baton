"""위키 정리: 등록한 문서를 읽고 주제별 글로 쓴다.

    pick → plan → write × N → save → pick → …

문서 하나(길면 그 한 부분)를 읽고 쓸 글을 정한 뒤, 글마다 따로 동시에 쓴다. 저장까지 끝나야 다음 문서로 넘어가므로
중간에 멈춰도 다 쓴 문서는 남는다. 차례를 기다리는 문서는 DB에서 읽는다. 그래서 정리하는 동안 등록한 문서도 이어서 읽는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, TypedDict, cast

from langchain.agents.structured_output import StructuredOutputError
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.runtime import Runtime
from langgraph.types import Send
from pydantic import BaseModel

from baton.context import RunContext, emit
from baton.domain.roles import LIBRARIAN
from baton.domain.wiki import PagePlan, WikiPage, WikiPlan, arrange_pages, check_page, cited, key, renumber, repair, room, tidy
from baton.graph import prompts
from baton.graph.agents import run_agent
from baton.graph.middleware import BudgetReached
from baton.graph.state import Phase
from baton.llm.errors import explain, outage

type Row = dict[str, Any]

NEAR = 40  # 이미 있는 글 가운데 모델에게 보여 줄 수
OTHERS = 3  # 글을 쓸 때 함께 읽힐, 다른 문서의 비슷한 조각의 수
TRIES = 2  # 답의 형식이 틀렸을 때까지 쳐서 물어보는 횟수
DRAFTS = 3  # 고쳐 가며 써 보는 횟수


class NothingWritten(RuntimeError):
    """정리하지 못했다."""


def gather(old: list[Row], new: list[Row] | None) -> list[Row]:
    """동시에 쓴 글들을 모은다. None을 받으면 비운다."""
    return [] if new is None else [*old, *new]


class WikiState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    turn: int
    document: Row  # 지금 읽는 문서와 그 부분. 비어 있으면 다 읽었다
    plan: list[Row]
    drafts: Annotated[list[Row], gather]
    saved: Annotated[list[Row], gather]  # 이번 정리에서 바뀐 글
    skipped: Annotated[list[str], gather]  # 정리하지 못한 문서의 이름
    report: str
    phase: Phase


class WriteInput(TypedDict):
    """글 하나에 건네는 것(`Send`)."""

    page: Row
    document: Row
    titles: list[str]  # 이번에 함께 쓰는 글의 제목


async def pick(state: WikiState, runtime: Runtime[RunContext]) -> Row:
    """다음에 읽을 문서를 고른다. 없으면 무엇이 바뀌었는지 적고 끝낸다."""
    fresh: Row = {"plan": [], "drafts": None, "phase": "pick"}
    document = await runtime.context.services.wiki.next_part()
    if document:
        emit("wiki.reading", document=document["id"], title=document["title"], part=document["part"], parts=document["parts"])
        return fresh | {"document": document}
    saved, skipped = state.get("saved", []), state.get("skipped", [])
    if skipped and not saved:
        raise NothingWritten(f"위키로 정리하지 못했습니다: {', '.join(skipped)}")
    text = report(saved, skipped)
    emit("report.ready", report=text)
    return fresh | {"document": {}, "report": text, "messages": [AIMessage(text)]}


async def plan(state: WikiState, runtime: Runtime[RunContext]) -> Row:
    """이 문서에서 새로 쓰거나 고칠 글을 정한다."""
    context, document = runtime.context, state["document"]
    wiki, passages = context.services.wiki, document["passages"]
    summary = await wiki.summary_page(document["id"], document["title"])
    opening = "\n".join([document["title"], *(p["heading"] for p in passages), *(p["content"][:300] for p in passages[:12])])
    request = prompts.wiki_plan(
        document, await wiki.index(NEAR, near=opening), rules=context.wiki_rules, summary=summary, limit=room(len(passages))
    )
    try:
        answer, _ = await _ask(context, [HumanMessage(request)], WikiPlan)
    except Exception as error:
        _pass_over(error, f"어떤 글을 쓸지 정하지 못했습니다({document['title']})")
        return {"plan": [], "phase": "plan"}
    names = await wiki.names()
    pages = arrange_pages(answer.pages, document=document["title"], summary=summary, passages=set(range(1, len(passages) + 1)), names=names)
    emit("wiki.planned", document=document["id"], pages=[{"title": p.title, "kind": p.kind, "known": key(p.title) in names} for p in pages])
    return {"plan": [p.model_dump() for p in pages], "phase": "plan"}


async def _ask[T: BaseModel](context: RunContext, messages: list[AnyMessage], schema: type[T]) -> tuple[T, list[AnyMessage]]:
    """정해진 형식의 답과 그때까지의 대화. 가렸던 값은 되돌려 준다. 형식이 틀리면 다시 묻는다."""
    for left in reversed(range(TRIES)):
        try:
            result = await run_agent(context, LIBRARIAN, messages, prompt=prompts.system(LIBRARIAN), schema=schema, tools=())
            return schema(**context.vault.unmask_all(result["structured_response"].model_dump())), result["messages"]
        except StructuredOutputError:
            if not left:
                raise
    raise AssertionError


def _pass_over(error: Exception, what: str) -> None:
    """이 글이나 이 문서만의 문제면 알리고 넘어간다. 모델을 쓸 수 없는 상태면 작업을 멈춰, 나중에 여기부터 이어서 한다."""
    if isinstance(error, GraphBubbleUp | BudgetReached) or outage(error):
        raise error
    emit("notice", level="warning", text=f"{what}: {explain(error)}")


def fan_out(state: WikiState) -> list[Send] | str:
    if not state["plan"]:
        return "save"
    titles = [p["title"] for p in state["plan"]]
    shared = {"document": state["document"], "titles": titles}
    return [Send("write", cast(WriteInput, {"page": page, **shared})) for page in state["plan"]]


async def write(state: WriteInput, runtime: Runtime[RunContext]) -> Row:
    """글 하나를 쓴다. 근거 번호와 링크는 코드로 확인하고, 틀리면 무엇이 틀렸는지 알려 주고 다시 쓰게 한다."""
    context, document, page = runtime.context, state["document"], PagePlan(**state["page"])
    wiki = context.services.wiki
    now = await wiki.find(page.title)
    # 다른 문서에 같은 이야기가 있으면 함께 읽힌다. 그래야 내용이 한 글에 모이고, 서로 다른 말도 드러난다
    positions = [document["passages"][i - 1]["position"] for i in page.passages]
    near = await wiki.alike(document["id"], positions, OTHERS) if page.kind != "summary" else []
    sources, new, also = number_sources(now, document, page.passages, near)
    # 지워진 문서의 근거는 사라져도 된다. 새 판으로 바꾼 문서라면 새 내용이 그 자리를 대신한다
    gone = [n for n, s in sources.items() if s["document_id"] is None]
    kept = [n for n in cited(now["body"]) if n in sources and n not in gone] if now else []
    index = await wiki.index(NEAR, near=f"{page.title}\n{page.about}")
    links = [t for t in dict.fromkeys([*state["titles"], *(p["title"] for p in index)]) if key(t) != key(page.title)]
    known = [*state["titles"], *await wiki.names()]
    read = "\n".join([*known, *(s["content"] for s in sources.values()), now["body"] if now else ""])

    request = prompts.wiki_page(
        page, now, {n: sources[n] for n in new}, {n: sources[n] for n in also}, gone=gone, links=links, rules=context.wiki_rules
    )
    messages: list[AnyMessage] = [HumanMessage(request)]
    best: tuple[tuple[bool, int], WikiPage] | None = None  # 잘못이 가장 적은 글
    for _ in range(DRAFTS):
        try:
            written, messages = await _ask(context, messages, WikiPage)
        except Exception as error:
            if best is None or not isinstance(error, StructuredOutputError):
                _pass_over(error, f"쓰지 못한 글이 있습니다({page.title})")
                return {"drafts": [], "phase": "write"}
            break  # 고쳐 달라고 한 답만 형식이 틀렸다. 앞에 쓴 것을 다듬어 쓴다
        answer = written.model_copy(update={"body": tidy(written.body, page.title, known)})
        problems = check_page(answer.body, sources, known, kept, read=read, summary=answer.summary)
        faults = (not answer.body, len(problems))
        if best is None or faults <= best[0]:
            best = faults, answer
        if not problems:
            break
        messages.append(HumanMessage(prompts.wiki_fix(problems)))
    assert best is not None
    answer = best[1]
    if not answer.body:
        emit("notice", level="warning", text=f"빈 글이라 건너뜁니다: {page.title}")
        return {"drafts": [], "phase": "write"}

    body, order = renumber(repair(answer.body, sources, known), sources)
    draft = {
        "page_id": now["id"] if now else None,
        "version": now["version"] if now else 0,
        "title": page.title,
        "kind": page.kind,
        "summary": " ".join(answer.summary.split()),
        "aliases": answer.aliases,
        "body": body,
        "sources": [{**sources[n], "n": i} for i, n in enumerate(order, 1)],
        "document_id": document["id"] if page.kind == "summary" else None,
        "reason": document["title"],
        "propose": not set(kept) <= set(cited(answer.body)),  # 앞 판에 있던 내용이 빠졌다. 사람이 보고 정하게 한다
    }
    emit("wiki.written", title=page.title, kind=page.kind)
    return {"drafts": [draft], "phase": "write"}


def number_sources(
    page: Row | None, document: Row, passages: Sequence[int], near: Sequence[Row] = ()
) -> tuple[dict[int, Row], list[int], list[int]]:
    """근거의 번호표, 이번에 읽은 조각의 번호들, 다른 문서에서 찾은 조각(`near`)의 번호들.

    지금 글의 근거는 번호를 바꾸지 않고, 새로 받은 것은 그 뒤 번호를 받는다.
    """
    sources = {s["n"]: s for s in page["sources"]} if page else {}
    seen = {(s["title"], s["content"]): n for n, s in sources.items()}

    def number(passage: Row) -> int:
        n = seen.get((passage["title"], passage["content"])) or max(sources, default=0) + 1
        sources[n] = passage
        return n

    new = [number({"document_id": document["id"], "title": document["title"], **document["passages"][i - 1]}) for i in passages]
    also = [number(passage) for passage in near]
    return sources, new, [n for n in also if n not in new]


async def save(state: WikiState, runtime: Runtime[RunContext]) -> Row:
    """쓴 글을 한꺼번에 저장하고 이 부분을 다 읽은 것으로 적는다."""
    context, document, drafts = runtime.context, state["document"], state["drafts"]
    wiki = context.services.wiki
    if not drafts:
        await wiki.give_up(document["id"])
        emit("notice", level="warning", text=f"글을 하나도 쓰지 못했습니다: {document['title']}")
        return {"skipped": [document["title"]], "phase": "save"}
    changes = await wiki.save(context.run_id, document, drafts)
    emit("wiki.saved", document=document["id"], title=document["title"], part=document["part"], parts=document["parts"], pages=changes)
    return {"saved": changes, "phase": "save"}


def report(saved: list[Row], skipped: list[str]) -> str:
    """무엇이 바뀌었는지. 같은 글을 여러 번 고쳤으면 한 번만 센다."""
    last: dict[str, Row] = {}
    for page in saved:
        before = last.get(page["id"])
        last[page["id"]] = page | {"change": "created"} if before and before["change"] == "created" else page
    lines = []
    for change, label in (("created", "새로 쓴 글"), ("updated", "고친 글"), ("proposed", "고칠 것을 제안한 글(확인이 필요합니다)")):
        if titles := [p["title"] for p in last.values() if p["change"] == change]:
            lines += [f"**{label} {len(titles)}개**", "", *(f"- [[{t}]]" for t in titles), ""]
    if skipped:
        lines += [f"**정리하지 못한 문서 {len(skipped)}개**", "", *(f"- {t}" for t in skipped)]
    return "\n".join(lines).strip() or "바뀐 글이 없습니다."


def build_wiki_graph(checkpointer: BaseCheckpointSaver[Any] | None = None) -> Any:
    graph = StateGraph(WikiState, context_schema=RunContext)
    graph.add_node("pick", pick)
    graph.add_node("plan", plan)
    graph.add_node("write", write, input_schema=WriteInput)
    graph.add_node("save", save)
    graph.add_edge(START, "pick")
    graph.add_conditional_edges("pick", lambda state: "plan" if state["document"] else END, ["plan", END])
    graph.add_conditional_edges("plan", fan_out, ["write", "save"])
    graph.add_edge("write", "save")
    graph.add_edge("save", "pick")
    return graph.compile(checkpointer=checkpointer, name="wiki")
