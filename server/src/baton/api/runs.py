"""작업: 만들기, 보기, 멈추고 잇기, 파일, 추적, 체크포인트."""

from __future__ import annotations

import asyncio
import io
import os
import re
import secrets
import subprocess
import sys
import zipfile
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from baton.api.deps import App, ShortText, Text, clear_uploads, uploaded
from baton.container import Container
from baton.domain.policy import RunOptions
from baton.runtime.bus import ALL
from baton.workspace import Workspace, media_type

router = APIRouter(prefix="/api", tags=["작업"])

MAX_UPLOAD = 50_000_000


class NewRun(BaseModel):
    message: Text
    options: RunOptions = Field(default_factory=RunOptions)
    files: list[str] = Field(default_factory=list, max_length=20, description="`POST /api/uploads`가 준 id")


class Message(BaseModel):
    message: Text
    files: list[str] = Field(default_factory=list, max_length=20)


class Rename(BaseModel):
    title: ShortText


class Fork(BaseModel):
    checkpoint_id: str
    options: RunOptions | None = Field(None, description="비우면 원래 작업의 설정을 그대로 쓴다")


@router.get("/runs")
async def list_runs(
    app: App, text: str = "", status: str | None = None, before: datetime | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 30
) -> list[dict[str, Any]]:
    """작업 찾기. `before`에 마지막으로 받은 작업의 `created_at`을 넣으면 그다음을 준다."""
    return await app.runs.find(text=text.strip(), status=status, before=before, limit=limit)


@router.post("/runs", status_code=201)
async def create_run(app: App, body: NewRun) -> dict[str, str]:
    """일을 맡긴다. 답은 `/events`로 따라가거나 `GET /api/runs/{id}`로 본다."""
    run_id = await app.manager.create(body.message, body.options, files=uploaded(app, body.files))
    await asyncio.to_thread(clear_uploads, app.settings.uploads, ids=body.files)
    return {"id": run_id}


@router.get("/runs/{run_id}")
async def get_run(app: App, run_id: str) -> dict[str, Any]:
    """화면 하나를 그릴 모든 것. 이어지는 변화는 `/events?after=<last_seq>`로 받는다."""
    detail = await app.runs.detail(run_id)
    if detail is None:
        raise HTTPException(404, "없는 작업입니다")
    return detail


@router.patch("/runs/{run_id}", status_code=204)
async def rename_run(app: App, run_id: str, body: Rename) -> None:
    """제목을 바꾼다."""
    await app.runs.rename(run_id, body.title)


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(app: App, run_id: str) -> None:
    """작업을 기록과 파일까지 지운다."""
    await app.manager.delete(run_id)


@router.post("/runs/{run_id}/messages", status_code=202)
async def send_message(app: App, run_id: str, body: Message) -> None:
    """끝난 작업에 이어서 요청한다."""
    await app.manager.send(run_id, body.message, files=uploaded(app, body.files))
    await asyncio.to_thread(clear_uploads, app.settings.uploads, ids=body.files)


@router.post("/runs/{run_id}/pause", status_code=202)
async def pause_run(app: App, run_id: str) -> None:
    """지금 하는 호출까지만 마치고 멈춘다."""
    await app.manager.pause(run_id)


@router.post("/runs/{run_id}/resume", status_code=202)
async def resume_run(app: App, run_id: str) -> None:
    """멈추거나 실패하거나 취소한 작업을 하던 자리부터 잇는다."""
    await app.manager.resume(run_id)


@router.post("/runs/{run_id}/retry", status_code=202)
async def retry_run(app: App, run_id: str) -> None:
    """실패했거나 건너뛴 단계만 다시 한다."""
    await app.manager.retry(run_id)


@router.post("/runs/{run_id}/cancel", status_code=202)
async def cancel_run(app: App, run_id: str) -> None:
    """바로 멈춘다. 기다리던 승인도 거둔다."""
    await app.manager.cancel(run_id)


@router.get("/runs/{run_id}/checkpoints")
async def list_checkpoints(app: App, run_id: str) -> list[dict[str, Any]]:
    """돌아갈 수 있는 시점."""
    return await app.manager.checkpoints(run_id)


@router.post("/runs/{run_id}/fork", status_code=201)
async def fork_run(app: App, run_id: str, body: Fork) -> dict[str, str]:
    """지난 시점에서 새 작업을 갈라 낸다. 원래 작업은 그대로 둔다."""
    return {"id": await app.manager.fork(run_id, body.checkpoint_id, body.options)}


# 실시간 ------------------------------------------------------


@router.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def follow_run(
    app: App, run_id: str, after: int = 0, last_event_id: Annotated[str | None, Header()] = None
) -> AsyncIterator[ServerSentEvent]:
    """이 작업의 사건을 실시간으로 보낸다. 끊겼다 다시 연결하면 브라우저가 알려 주는 번호(`Last-Event-ID`) 뒤부터 보낸다."""
    start = int(last_event_id) if last_event_id and last_event_id.isdigit() else after
    async for event in app.manager.follow(run_id, start):
        yield ServerSentEvent(data=event, id=str(event["seq"]) if "seq" in event else None)


@router.get("/events", response_class=EventSourceResponse)
async def follow_all(app: App) -> AsyncIterator[ServerSentEvent]:
    """모든 작업의 상태와 승인 요청. 목록과 알림에 쓴다."""
    with app.bus.listen(ALL) as queue:
        yield ServerSentEvent(comment="연결됨")
        while True:
            try:
                yield ServerSentEvent(data=await queue.get())
            except asyncio.QueueShutDown:
                return


# 추적 -------------------------------------------------------


@router.get("/runs/{run_id}/calls")
async def list_calls(app: App, run_id: str) -> list[dict[str, Any]]:
    """모델 호출마다 걸린 시간, 토큰, 요금."""
    return await app.runs.calls(run_id)


@router.get("/calls/{call_id}")
async def get_call(app: App, call_id: str) -> dict[str, Any]:
    """모델에게 실제로 보낸 글과 받은 답."""
    call = await app.runs.call(call_id)
    if call is None:
        raise HTTPException(404, "없는 기록입니다")
    return call


# 파일 -------------------------------------------------------


@router.post("/uploads", status_code=201)
async def upload(app: App, files: list[UploadFile]) -> list[dict[str, Any]]:
    """작업에 붙일 파일을 먼저 올린다."""
    out = []
    for file in files:
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"파일은 {MAX_UPLOAD // 1_000_000}MB까지 붙일 수 있습니다: {file.filename}")
        upload_id = secrets.token_hex(8)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(file.filename or "file").name).strip(". ") or "file"
        folder = app.settings.uploads / upload_id
        await asyncio.to_thread(_store, folder, name, data)
        out.append({"id": upload_id, "name": name, "size": len(data)})
    return out


def _store(folder: Path, name: str, data: bytes) -> None:
    folder.mkdir(parents=True)
    (folder / name).write_bytes(data)


@router.get("/runs/{run_id}/files")
async def list_files(app: App, run_id: str) -> list[dict[str, Any]]:
    """작업 폴더의 파일."""
    files = await asyncio.to_thread(_workspace(app, run_id).files)
    return [{"path": f.path, "size": f.size, "modified": f.modified, "type": media_type(f.path)} for f in files]


@router.get("/runs/{run_id}/files/{path:path}")
async def get_file(app: App, run_id: str, path: str, download: bool = False) -> FileResponse:
    """파일 하나. `download=true` 면 내려받는다."""
    file = _workspace(app, run_id).path(path)
    if not file.is_file():
        raise HTTPException(404, "없는 파일입니다")
    kind = media_type(path)
    if kind.startswith("text/") or kind in ("application/json", "application/javascript", "image/svg+xml"):
        kind += "; charset=utf-8"
    # 에이전트가 만든 HTML을 이 앱과 다른 출처로 취급하게 한다. 그 안의 스크립트가 이 앱의 API를 부를 수 없다.
    headers = {"Content-Security-Policy": "sandbox allow-scripts allow-modals", "Cache-Control": "no-store"}
    return FileResponse(file, media_type=kind, headers=headers, filename=file.name if download else None)


@router.get("/runs/{run_id}/archive")
async def get_archive(app: App, run_id: str) -> Response:
    """작업 폴더 전체를 압축 파일로."""
    data = await asyncio.to_thread(_zip, _workspace(app, run_id))
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="baton-{run_id}.zip"'})


@router.post("/runs/{run_id}/open", status_code=204)
async def open_folder(app: App, run_id: str) -> None:
    """이 PC의 파일 탐색기에서 작업 폴더를 연다. 서버와 화면이 같은 PC에 있을 때만 쓸모가 있다."""
    await asyncio.to_thread(_open, _workspace(app, run_id).root)


def _open(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(folder)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", folder])


def _workspace(app: Container, run_id: str) -> Workspace:
    folder = app.manager.folder(run_id)
    if not run_id.isalnum() or not folder.is_dir():
        raise HTTPException(404, "작업 폴더가 없습니다")
    return Workspace(folder)


def _zip(workspace: Workspace) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in workspace.walk():
            archive.write(workspace.path(file.path), file.path)
    return buffer.getvalue()
