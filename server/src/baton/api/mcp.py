"""연결할 외부 MCP 서버."""

from __future__ import annotations

import re
import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from baton.api.deps import App
from baton.db.pool import js

router = APIRouter(prefix="/api/mcp-servers", tags=["MCP"])

HIDDEN = "••••••"
_REFERENCE = re.compile(r"^[^$]*\$\{\w+\}[^$]*$")


class ServerConfig(BaseModel):
    """`command` 면 프로그램을 실행해 연결하고(stdio), `url`이면 HTTP로 연결한다."""

    command: str = ""
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _one_way(self) -> ServerConfig:
        if bool(self.command) == bool(self.url):
            raise ValueError("command와 url 중 하나만 적으세요")
        return self


class ServerBody(BaseModel):
    name: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")]
    config: ServerConfig
    trust: Literal["ask", "readonly", "always"] = "ask"
    enabled: bool = True


@router.get("")
async def list_servers(app: App) -> list[dict[str, Any]]:
    """연결한 서버와 받아 온 도구. 직접 적은 키는 가려서 준다."""
    rows = await app.db.rows("select * from mcp_servers order by name")
    return [row | {"config": _hidden(row["config"])} for row in rows]


@router.post("", status_code=201)
async def add_server(app: App, body: ServerBody) -> dict[str, str]:
    """서버를 더하고 연결해 본다."""
    if await app.db.value("select 1 from mcp_servers where name = %s", (body.name,)):
        raise HTTPException(409, "같은 이름의 서버가 있습니다")
    server_id = secrets.token_hex(6)
    await app.db.run(
        "insert into mcp_servers (id, name, config, trust, enabled) values (%s, %s, %s, %s, %s)",
        (server_id, body.name, js(body.config.model_dump(exclude_defaults=True)), body.trust, body.enabled),
    )
    await app.services.mcp.check(body.name)
    return {"id": server_id}


@router.put("/{server_id}", status_code=204)
async def update_server(app: App, server_id: str, body: ServerBody) -> None:
    """서버를 고치고 다시 연결한다."""
    old = await app.db.row("select name, config from mcp_servers where id = %s", (server_id,))
    if old is None:
        raise HTTPException(404, "없는 서버입니다")
    config = _restored(body.config.model_dump(exclude_defaults=True), old["config"])
    await app.services.mcp.forget(old["name"])
    await app.db.run(
        "update mcp_servers set name = %s, config = %s, trust = %s, enabled = %s where id = %s",
        (body.name, js(config), body.trust, body.enabled, server_id),
    )
    if body.enabled:
        await app.services.mcp.check(body.name)


@router.post("/{server_id}/check", status_code=204)
async def check_server(app: App, server_id: str) -> None:
    """다시 연결해 도구 목록을 새로 받는다."""
    name = await app.db.value("select name from mcp_servers where id = %s", (server_id,))
    if name is None:
        raise HTTPException(404, "없는 서버입니다")
    await app.services.mcp.check(name)


@router.delete("/{server_id}", status_code=204)
async def delete_server(app: App, server_id: str) -> None:
    """연결을 끊고 지운다."""
    if name := await app.db.value("delete from mcp_servers where id = %s returning name", (server_id,)):
        await app.services.mcp.forget(name)


def _hidden(config: dict[str, Any]) -> dict[str, Any]:
    """직접 적은 키는 돌려주지 않는다. `${이름}`으로 적은 것은 값이 아니라 이름이라 보여도 된다."""

    def hide(values: dict[str, str]) -> dict[str, str]:
        return {k: v if _REFERENCE.match(v) else HIDDEN for k, v in values.items()}

    return config | {part: hide(config[part]) for part in ("env", "headers") if part in config}


def _restored(config: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    """화면이 가려진 값을 그대로 돌려보내면 원래 값을 지킨다."""
    for part in ("env", "headers"):
        for key, value in config.get(part, {}).items():
            if value == HIDDEN:
                config[part][key] = old.get(part, {}).get(key, "")
    return config
