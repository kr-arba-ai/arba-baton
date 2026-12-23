"""지식(등록한 문서)과 장기 기억."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel, Field

from baton.api.deps import App, ShortText, Text
from baton.container import Container
from baton.tools.people import MEMORY
from baton.tools.web import Unreadable, read_page
from baton.workspace import media_type

router = APIRouter(prefix="/api", tags=["지식"])

MAX_DOCUMENT = 30_000_000


class NewDocument(BaseModel):
    title: ShortText
    text: Text


class Link(BaseModel):
    url: str = Field(min_length=1, max_length=2000, description="https:// 로 시작하는 공개된 주소")


@router.get("/documents")
async def list_documents(app: App) -> list[dict[str, Any]]:
    """등록한 문서. 위키에 정리했으면 요약도 함께 준다."""
    return await app.services.knowledge.documents()


@router.post("/documents/upload", status_code=201)
async def upload_documents(app: App, files: list[UploadFile]) -> list[dict[str, Any]]:
    """파일을 등록한다(글, 마크다운, 코드, PDF). 내용이 같은 문서는 다시 등록하지 않는다."""
    out = []
    for file in files:
        name, data = file.filename or "문서", await file.read(MAX_DOCUMENT + 1)
        if len(data) > MAX_DOCUMENT:
            raise HTTPException(413, f"문서는 {MAX_DOCUMENT // 1_000_000}MB까지 등록할 수 있습니다: {name}")
        document_id, created = await app.services.knowledge.add(name, data, media_type(name))
        out.append(await _added(app, document_id, name, created))
    await app.librarian.registered([d["id"] for d in out if d["created"]])
    return out


@router.post("/documents", status_code=201)
async def write_document(app: App, body: NewDocument) -> dict[str, Any]:
    """글을 바로 적어 등록한다."""
    document_id, created = await app.services.knowledge.add(body.title, body.text.encode(), "text/markdown")
    await app.librarian.registered([document_id] if created else [])
    return await _added(app, document_id, body.title, created)


@router.post("/documents/link", status_code=201)
async def add_link(app: App, body: Link) -> dict[str, Any]:
    """웹 페이지를 읽어 등록한다. 같은 주소를 다시 넣으면 새 내용으로 바꾼다."""
    url = body.url.strip()
    page, title, text = await read_page(url if re.match(r"https?://", url, re.I) else f"https://{url}", body_only=True)
    if len(text) < 50:
        raise Unreadable("페이지에서 읽을 글을 찾지 못했습니다. 로그인이 필요하거나 스크립트로 그리는 페이지일 수 있습니다")
    title = title[:200] or page.url
    document_id, change = await app.services.knowledge.add_link(page.url, title, text)
    await app.librarian.registered([document_id] if change != "same" else [])
    return await _added(app, document_id, title, change == "created") | {"updated": change == "updated"}


async def _added(app: Container, document_id: str, title: str, created: bool) -> dict[str, Any]:
    """`same_name`은 이름이 같은 다른 문서다. 새 판을 올린 것이면 옛것을 지우라고 화면에서 권한다."""
    same = await app.services.knowledge.same_name(title, document_id) if created else []
    return {"id": document_id, "title": title, "created": created, "same_name": same}


@router.get("/documents/search")
async def search_documents(app: App, q: str, limit: int = 8) -> list[dict[str, Any]]:
    """에이전트의 `search_knowledge`가 보는 것과 같은 결과."""
    found = await app.services.knowledge.search(q, min(limit, 30))
    return [{"content": d.page_content, **d.metadata} for d in found]


@router.get("/documents/{document_id}")
async def get_document(app: App, document_id: str) -> list[dict[str, Any]]:
    """문서를 어떻게 조각냈는지."""
    return await app.services.knowledge.chunks(document_id)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(app: App, document_id: str) -> None:
    """문서를 지운다."""
    if not await app.services.knowledge.remove(document_id):
        raise HTTPException(404, "없는 문서입니다")


@router.get("/memories")
async def list_memories(app: App) -> list[dict[str, Any]]:
    """에이전트가 `remember` 도구로 적어 둔 것. LangGraph Store에 있다."""
    items = await app.store.asearch(MEMORY, limit=200)
    return [{"id": item.key, **item.value} for item in sorted(items, key=lambda i: i.created_at, reverse=True)]


@router.delete("/memories/{memory_id}", status_code=204)
async def delete_memory(app: App, memory_id: str) -> None:
    """기억을 지운다."""
    await app.store.adelete(MEMORY, memory_id)
