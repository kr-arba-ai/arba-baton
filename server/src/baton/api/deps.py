"""라우터들이 함께 쓰는 것."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from pydantic import StringConstraints

from baton.container import Container

UPLOAD_KEEP = 24 * 3600  # 올려 놓고 쓰지 않은 파일을 남겨 두는 시간(초)


def get_container(request: Request) -> Container:
    return cast(Container, request.app.state.container)


App = Annotated[Container, Depends(get_container)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100_000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def uploaded(app: Container, ids: list[str]) -> list[tuple[Path, str]]:
    """올려 둔 파일들의 (위치, 이름)."""
    found = []
    for upload_id in ids:
        folder = app.settings.uploads / upload_id
        if not upload_id.isalnum() or not folder.is_dir():
            raise HTTPException(422, "올린 파일을 찾을 수 없습니다. 다시 올려 주세요")
        found += [(file, file.name) for file in folder.iterdir()]
    return found


def clear_uploads(folder: Path, *, ids: list[str] | None = None) -> None:
    """`ids`를 주면 그것들을, 아니면 오래된 것들을 지운다."""
    if not folder.exists():
        return
    old = time.time() - UPLOAD_KEEP
    for item in [folder / i for i in ids] if ids is not None else [f for f in folder.iterdir() if f.stat().st_mtime < old]:
        shutil.rmtree(item, ignore_errors=True)
