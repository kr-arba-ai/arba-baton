"""이 앱을 다른 AI 도구에서 쓰게 하는 MCP 서버(`/mcp`).

Claude Code, Codex 같은 MCP 클라이언트가 일을 통째로 맡기고 결과를 받아 갈 수 있다. 위험한 일의 승인은 여전히 이 앱의
화면에서 사람이 한다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from baton.container import Container
from baton.domain.policy import RunOptions
from baton.tools.knowledge import document_link, page_link

ABOUT = """바톤은 여러 에이전트가 나눠서 일하는 오케스트레이터다. 조사, 문서, 코드처럼 여러 단계가 필요한 일을 `run_task`로 맡긴다.
오래 걸리면 상태가 `running`으로 돌아온다. 그때는 `get_task`로 다시 확인한다. `waiting`이면 사용자가 화면에서 승인해야 이어진다."""

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def build_mcp(get: Callable[[], Container]) -> FastMCP:
    server: FastMCP = FastMCP("baton", instructions=ABOUT)

    @server.tool
    async def run_task(
        goal: Annotated[str, Field(min_length=1, description="맡길 일. 원하는 결과와 조건을 함께 적는다")],
        wait_seconds: Annotated[int, Field(ge=0, le=600, description="이 시간까지 기다렸다가 돌려준다")] = 120,
    ) -> dict[str, Any]:
        """에이전트 팀에 일을 맡긴다."""
        app = get()
        defaults = RunOptions(**(await app.config.values())["options"])
        options = defaults.model_copy(update={"approval": "risky" if defaults.approval == "all" else defaults.approval})
        run_id = await app.manager.create(goal, options, source="mcp")
        try:
            async with asyncio.timeout(wait_seconds):
                await app.manager.wait(run_id)
        except TimeoutError:
            pass
        return await _describe(app, run_id)

    @server.tool(annotations=READ)
    async def get_task(task_id: str) -> dict[str, Any]:
        """맡긴 일의 상태와 결과."""
        return await _describe(get(), task_id)

    @server.tool(annotations=READ)
    async def list_tasks(limit: Annotated[int, Field(ge=1, le=50)] = 10) -> list[dict[str, Any]]:
        """최근에 맡긴 일들."""
        rows = await get().runs.find(limit=limit)
        return [{"id": r["id"], "title": r["title"], "status": r["status"], "created_at": r["created_at"].isoformat()} for r in rows]

    @server.tool(annotations=READ)
    async def search_knowledge(
        query: Annotated[str, Field(min_length=1)], limit: Annotated[int, Field(ge=1, le=20)] = 6
    ) -> list[dict[str, Any]]:
        """바톤에 등록해 둔 문서에서 관련 있는 부분을 찾는다. `url`은 그 부분을 사람이 열어 볼 수 있는 주소다."""
        app = get()
        found = await app.services.knowledge.search(query, limit)
        return [
            {
                "title": d.metadata["title"],
                "heading": d.metadata["heading"],
                "content": d.page_content,
                "url": _address(app, document_link(d.metadata["document_id"], d.metadata["position"])),
            }
            for d in found
        ]

    @server.tool(annotations=READ)
    async def read_wiki(
        title: Annotated[str, Field(description="글의 제목. 비우면 글 목록을 준다")] = "",
    ) -> dict[str, Any]:
        """등록한 문서를 주제별로 정리해 둔 위키를 읽는다. 여러 문서에 흩어진 내용을 한 번에 볼 때 쓴다."""
        app = get()
        wiki = app.services.wiki
        if not title.strip():
            return {"pages": [{"title": p["title"], "summary": p["summary"]} for p in await wiki.pages()]}
        page = await wiki.find(title)
        if page is None:
            raise ToolError(f"없는 글입니다: {title}")
        sources = [{"n": s["n"], "title": s["title"], "heading": s["heading"], "content": s["content"]} for s in page["sources"]]
        return {"title": page["title"], "body": page["body"], "sources": sources, "url": _address(app, page_link(page["title"]))}

    return server


def _address(app: Container, path: str) -> str:
    return f"http://{app.settings.host}:{app.settings.port}{path}"


async def _describe(app: Container, run_id: str) -> dict[str, Any]:
    detail = await app.runs.detail(run_id)
    if detail is None:
        raise ToolError("없는 작업입니다")
    run, folder = detail["run"], app.manager.folder(run_id)
    out = {
        "id": run_id,
        "title": run["title"],
        "status": run["status"],
        "report": run["report"],
        "error": run["error"],
        "steps": [{"title": s["title"], "status": s["status"]} for s in detail["steps"]],
        "folder": str(folder),
        "url": _address(app, f"/runs/{run_id}"),
    }
    if waiting := [a["title"] for a in detail["approvals"] if a["status"] == "pending"]:
        out["waiting_for"] = waiting
    return out
