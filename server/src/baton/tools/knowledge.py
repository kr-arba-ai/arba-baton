"""등록해 둔 문서와, 그 문서를 정리한 위키에서 찾는 도구."""

from typing import Any
from urllib.parse import quote

from langchain.tools import tool
from langchain_core.tools import ToolException

from baton.context import RunContext, Tool
from baton.domain.wiki import cite, cited
from baton.guard.quote import quoted

NOTHING = "관련된 내용이 없다"


def document_link(document_id: str, position: int) -> str:
    """지식 화면에서 문서의 그 부분을 펼치는 주소."""
    return f"/knowledge?doc={document_id}&at={position}"


def page_link(title: str) -> str:
    return f"/knowledge?page={quote(title)}"


@tool(parse_docstring=True)
async def search_knowledge(query: str, runtime: Tool) -> str:
    """사용자가 등록해 둔 문서에서 관련 있는 부분을 찾는다. 쓴 내용에는 출처를 밝힌다.

    Args:
        query: 찾을 내용. 핵심 낱말이 들어간 문장이나 낱말들
    """
    context: RunContext = runtime.context
    documents = await context.services.knowledge.as_retriever(k=6).ainvoke(query)
    pages = await context.services.wiki.search(query, 2)
    if context.shelf:  # 지식에 묻는 중이다. 답에 번호로 근거를 단다
        shelf = context.shelf
        found = [*(shelf.page(p) for p in pages), *(shelf.passage({**d.metadata, "content": d.page_content}) for d in documents)]
        return "\n\n".join(found) or NOTHING
    found = [quoted("wiki", p["summary"], title=p["title"], link=page_link(p["title"])) for p in pages]
    for d in documents:
        link = document_link(d.metadata["document_id"], d.metadata["position"])
        found.append(quoted("document", d.page_content, title=d.metadata["title"], section=d.metadata["heading"], link=link))
    if not found:
        return NOTHING
    return "\n\n".join([*found, "쓴 내용에는 `[문서 제목](link에 적힌 주소)`로 출처를 붙인다. 위키 글의 전문은 read_wiki로 읽는다."])


@tool(parse_docstring=True)
async def read_wiki(title: str, runtime: Tool) -> str:
    """등록한 문서를 주제별로 정리해 둔 위키 글 하나를 읽는다. 여러 문서에 흩어진 내용을 한 번에 볼 때 쓴다.

    Args:
        title: 글의 제목
    """
    context: RunContext = runtime.context
    page = await context.services.wiki.find(title)
    if page is None:
        near = [p["title"] for p in await context.services.wiki.search(title, 5)]
        raise ToolException(f"없는 글이다: {title}." + (f" 비슷한 글: {', '.join(near)}" if near else " 문서는 search_knowledge로 찾는다"))
    if context.shelf:
        return context.shelf.page(page, limit=20_000)
    return wiki_text(page)


def wiki_text(page: dict[str, Any]) -> str:
    """글과, 본문의 번호가 가리키는 문서들."""
    used = set(cited(page["body"]))
    notes = [_note(s) for s in page["sources"] if s["n"] in used]
    body = cite(page["body"], lambda n: [n]) + ("\n\n근거\n" + "\n".join(notes) if notes else "")
    return quoted("wiki", body, title=page["title"], link=page_link(page["title"]))


def _note(source: dict[str, Any]) -> str:
    name = " › ".join(filter(None, [source["title"], source["heading"]]))
    where = document_link(source["document_id"], source["position"]) if source["document_id"] else "지워진 문서"
    return f"[{source['n']}] {name} ({where})"
