"""등록해 둔 문서에서 찾는 도구."""

from langchain.tools import tool

from baton.context import RunContext, Tool
from baton.guard.quote import quoted


@tool(parse_docstring=True)
async def search_knowledge(query: str, runtime: Tool) -> str:
    """사용자가 등록해 둔 문서에서 관련 있는 부분을 찾는다. 쓴 내용은 문서 제목을 출처로 밝힌다.

    Args:
        query: 찾을 내용. 핵심 낱말이 들어간 문장이나 낱말들
    """
    context: RunContext = runtime.context
    documents = await context.services.knowledge.as_retriever(k=6).ainvoke(query)
    if not documents:
        return "관련된 내용이 없다"
    return "\n\n".join(quoted("document", d.page_content, title=d.metadata["title"], section=d.metadata["heading"]) for d in documents)
