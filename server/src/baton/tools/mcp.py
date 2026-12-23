"""연결한 MCP 서버의 도구를 LangChain 도구로 가져온다(`langchain.mcp`).

서버마다 연결을 하나 열어 두고 모든 작업이 함께 쓴다. 설정은 다른 MCP 클라이언트와 같은 모양이다:
`{"command": "npx", "args": [...], "env": {...}}` 또는 `{"url": "https://…/mcp", "headers": {...}}`.
키는 `${GITHUB_TOKEN}`처럼 적는다. 연결할 때 환경변수에서 채우므로 DB에는 이름만 남는다.
"""

import asyncio
import logging
import os
import re
import warnings
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from langchain_core._api import LangChainBetaWarning
from langchain_core.tools import BaseTool

from baton.db.pool import Db, js

with warnings.catch_warnings():
    warnings.simplefilter("ignore", LangChainBetaWarning)
    from langchain.mcp import MCPAdapter

log = logging.getLogger(__name__)

_VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class McpUnavailable(RuntimeError):
    """MCP 서버에 연결하지 못했다."""


@dataclass(frozen=True)
class _Connection:
    adapter: MCPAdapter
    tools: list[BaseTool]


class McpHub:
    def __init__(self, db: Db):
        self._db = db
        self._open: dict[str, _Connection] = {}
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def tools(self, name: str) -> list[BaseTool]:
        """서버의 도구. 처음 쓸 때 연결한다."""
        async with self._locks[name]:
            if name not in self._open:
                row = await self._db.row("select config, trust from mcp_servers where name = %s and enabled", (name,))
                if row is None:
                    raise McpUnavailable(f"MCP 서버 `{name}`이 없거나 꺼져 있습니다")
                self._open[name] = await _connect(name, row["config"], row["trust"])
            return self._open[name].tools

    async def check(self, name: str) -> None:
        """다시 연결해 보고 도구 목록이나 오류를 DB에 남긴다."""
        await self.forget(name)
        found, error = [], ""
        try:
            found = [
                {"name": t.name, "description": t.description, "read_only": (t.metadata or {})["read_only"]} for t in await self.tools(name)
            ]
        except McpUnavailable as problem:
            error = str(problem)
        await self._db.run("update mcp_servers set tools = %s, error = %s, checked_at = now() where name = %s", (js(found), error, name))

    async def forget(self, name: str) -> None:
        async with self._locks[name]:
            if connection := self._open.pop(name, None):
                await _close(connection)

    async def close(self) -> None:
        for name in list(self._open):
            await self.forget(name)


async def _connect(name: str, config: dict[str, Any], trust: str) -> _Connection:
    try:
        # 도구가 실행 중에 사용자에게 되묻는 기능(elicitation)은 거절한다. 질문은 ask_user 한 길로만 받는다.
        client = Client({"mcpServers": {name: _expand(config)}}, timeout=120, init_timeout=30, elicitation_handler=_decline)
        adapter = await MCPAdapter(client).__aenter__()
        tools = [_adapt(name, trust, tool) for tool in await adapter.list_tools()]
    except Exception as error:
        log.debug("MCP 연결 실패: %s", name, exc_info=True)
        raise McpUnavailable(f"MCP 서버 `{name}`에 연결하지 못했습니다: {_reason(error)}") from error
    return _Connection(adapter, tools)


def _adapt(server: str, trust: str, tool: BaseTool) -> BaseTool:
    """이름에 서버를 붙여 다른 도구와 겹치지 않게 하고, 승인 규칙이 볼 정보를 달아 둔다."""
    described = (tool.metadata or {}).get("mcp", {}).get("tool", {}).get("annotations", {})
    return tool.model_copy(
        update={
            "name": f"{server}__{re.sub(r'[^A-Za-z0-9_-]', '_', tool.name)}"[:64],
            "metadata": {"mcp_server": server, "trust": trust, "read_only": bool(described.get("read_only_hint"))},
        }
    )


async def _close(connection: _Connection) -> None:
    client = connection.adapter.client
    if isinstance(client, Client):
        await client.close()  # type: ignore[no-untyped-call]


async def _decline(*_: Any) -> ElicitResult[Any]:
    return ElicitResult(action="decline")


def _expand(value: Any) -> Any:
    if isinstance(value, str):
        return _VARIABLE.sub(lambda m: _environment(m.group(1)), value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


def _environment(name: str) -> str:
    if (value := os.environ.get(name)) is None:
        raise McpUnavailable(f"환경변수 {name}의 값이 없습니다. .env에 적고 서버를 다시 시작하세요")
    return value


def _reason(error: BaseException) -> str:
    """비동기 작업 묶음에서 난 오류는 겹겹이 싸여 온다. 가장 안쪽 것이 실제 이유다."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return str(error) or type(error).__name__
