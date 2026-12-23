"""위키와 지식에 묻기."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints

from baton.api.deps import App, ShortText, Text
from baton.domain.effort import Effort
from baton.domain.wiki import TITLE, clean_title
from baton.llm.registry import split_spec

router = APIRouter(prefix="/api", tags=["위키"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE)]


class Question(BaseModel):
    question: Text
    model: str = Field("", description="빈 글이면 설정에서 정한 지식 모델")
    effort: Effort = Field("", description="고른 모델이 생각할 정도")


class Build(BaseModel):
    documents: list[str] | None = Field(None, description="반영할 문서의 id. 비우면 아직 반영하지 않은 것 모두")


class PageBody(BaseModel):
    title: Name
    kind: Literal["summary", "concept", "entity", "howto", "answer"] = "concept"
    summary: str = Field("", max_length=300)
    aliases: list[ShortText] = Field(default_factory=list, max_length=12)
    body: Text


class PageEdit(PageBody):
    version: int = Field(description="보면서 고친 판. 그 사이에 글이 바뀌었으면 저장하지 않는다")


class Restore(BaseModel):
    version: int


class Proposal(BaseModel):
    accept: bool


class Answer(BaseModel):
    run_id: str
    turn: int = Field(ge=1)


# 묻기 -------------------------------------------------------


@router.post("/ask", status_code=201)
async def ask(app: App, body: Question) -> dict[str, str]:
    """등록한 문서에 묻는다. 답은 `GET /api/runs/{id}`나 `/events`로 받고, 이어서 물을 때는 `/messages`로 보낸다."""
    if body.model:
        split_spec(body.model)
    return {"id": await app.librarian.ask(body.question, body.model, body.effort)}


@router.get("/ask")
async def list_asks(app: App, limit: int = 20) -> list[dict[str, Any]]:
    """전에 물은 것."""
    rows = await app.runs.find(sources=["ask"], limit=max(1, min(limit, 100)))
    return [{k: r[k] for k in ("id", "title", "status", "turn", "report", "created_at")} for r in rows]


# 위키 -------------------------------------------------------


@router.get("/wiki")
async def get_wiki(app: App) -> dict[str, Any]:
    """글 목록, 마지막 정리, 바뀐 기록, 사람이 봐야 할 것."""
    wiki = app.services.wiki
    pages, log, troubles, run = await asyncio.gather(wiki.pages(), wiki.log(), wiki.troubles(), app.librarian.latest())
    brief = run and {k: run[k] for k in ("id", "status", "error", "model", "model_calls", "created_at", "finished_at")}
    return {"pages": pages, "log": log, "troubles": troubles, "run": brief}


@router.post("/wiki/build", status_code=202)
async def build_wiki(app: App, body: Build) -> dict[str, str]:
    """문서를 읽어 위키에 반영한다. 모델을 부른다."""
    return {"id": await app.librarian.build(body.documents)}


@router.post("/wiki/pages", status_code=201)
async def create_page(app: App, body: PageBody) -> dict[str, str]:
    """글을 직접 쓴다."""
    new: dict[str, Any] = {**body.model_dump(), "title": _title(body.title)}
    return {"id": await app.services.wiki.create(**new, reason="직접 씀")}


@router.get("/wiki/pages/{page_id}")
async def get_page(app: App, page_id: str) -> dict[str, Any]:
    """글 하나와 그 근거, 이어진 글, 지난 판."""
    return _found(await app.services.wiki.page(page_id))


@router.put("/wiki/pages/{page_id}", status_code=204)
async def edit_page(app: App, page_id: str, body: PageEdit) -> None:
    """글을 직접 고친다. 고친 글은 모델이 덮어쓰지 않고 제안만 한다."""
    new = body.model_dump(exclude={"version"}) | {"title": _title(body.title)}
    _found(await app.services.wiki.edit(page_id, body.version, new))


@router.delete("/wiki/pages/{page_id}", status_code=204)
async def delete_page(app: App, page_id: str) -> None:
    """글을 지운다. 지난 판도 함께 지워진다."""
    _found(await app.services.wiki.remove(page_id))


@router.get("/wiki/pages/{page_id}/revisions/{version}")
async def get_revision(app: App, page_id: str, version: int) -> dict[str, Any]:
    """지난 판 하나."""
    return _found(await app.services.wiki.revision(page_id, version))


@router.post("/wiki/pages/{page_id}/restore", status_code=204)
async def restore_page(app: App, page_id: str, body: Restore) -> None:
    """지난 판으로 되돌린다. 지금 판도 기록에 남는다."""
    _found(await app.services.wiki.restore(page_id, body.version))


@router.post("/wiki/pages/{page_id}/proposal", status_code=204)
async def decide_proposal(app: App, page_id: str, body: Proposal) -> None:
    """모델이 제안한 새 내용을 받아들이거나 버린다."""
    wiki = app.services.wiki
    _found(await (wiki.accept(page_id) if body.accept else wiki.dismiss(page_id)))


@router.post("/wiki/answers", status_code=201)
async def keep_answer(app: App, body: Answer) -> dict[str, str]:
    """물음의 답을 위키 글로 남긴다."""
    return {"id": await app.librarian.keep(body.run_id, body.turn)}


@router.get("/wiki/export")
async def export_wiki(app: App) -> Response:
    """위키 전체를 마크다운 파일로. Obsidian에서 바로 열 수 있다."""
    data = await app.services.wiki.export()
    return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="baton-wiki.zip"'})


def _title(text: str) -> str:
    title = clean_title(text)
    if not title:
        raise HTTPException(422, "제목에 쓸 수 없는 글자만 있습니다")
    return title


def _found[T](value: T | None) -> T:
    if not value:
        raise HTTPException(404, "없는 글입니다")
    return value
