"""도구 다리: CLI가 부른 도구를 LangChain 쪽으로 넘겨주는 로컬 MCP 서버.

CLI는 도구를 MCP로만 받는다. 이 서버는 도구를 직접 실행하지 않는다. 호출이 오면 해당 세션에 알리고,
LangGraph가 그 도구를 실행해 결과(ToolMessage)를 돌려줄 때까지 응답을 붙잡아 둔다. 그래서 승인·기록·재시도 같은
LangChain 미들웨어가 다른 모델을 쓸 때와 똑같이 동작한다.
"""

from __future__ import annotations

import asyncio
import contextlib
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol

import mcp_types as types
import uvicorn
from mcp.server import Server, ServerRequestContext

SERVER_NAME = "baton"
TOOL_PREFIX = f"mcp__{SERVER_NAME}__"
_HEADER = "x-baton-session"


@dataclass(frozen=True)
class ToolResult:
    text: str
    is_error: bool = False


class ToolHost(Protocol):
    """다리에 붙는 쪽(CLI 세션)."""

    def tool_specs(self) -> list[types.Tool]: ...

    async def wait_result(self, call_id: str) -> ToolResult: ...


class _InnerServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        """본 서버의 Ctrl+C 처리를 가로채지 않는다."""
        yield


class ToolBridge:
    def __init__(self) -> None:
        self._hosts: dict[str, ToolHost] = {}
        self._server: _InnerServer | None = None
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._port = 0

    async def start(self) -> None:
        async with self._lock:
            if self._task and not self._task.done():
                return
            mcp: Server[Any] = Server(SERVER_NAME, on_list_tools=self._list_tools, on_call_tool=self._call_tool)
            app = mcp.streamable_http_app(stateless_http=True, host="127.0.0.1")
            config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", access_log=False, timeout_graceful_shutdown=1)
            self._server = _InnerServer(config)
            self._task = asyncio.create_task(self._server.serve(), name="baton-tool-bridge")
            while not self._server.started:
                if self._task.done():
                    self._task.result()
                    raise RuntimeError("도구 다리 서버가 켜지지 않았습니다")
                await asyncio.sleep(0.01)
            self._port = self._server.servers[0].sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._server and self._task:
            self._server.should_exit = True
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._task, 5)
        self._server = self._task = None

    def attach(self, host: ToolHost) -> tuple[str, dict[str, Any]]:
        """세션을 붙이고 (표, CLI에 줄 MCP 설정)을 돌려준다. 표를 모르면 다른 세션의 도구를 부를 수 없다."""
        token = secrets.token_urlsafe(24)
        self._hosts[token] = host
        config = {
            "mcpServers": {
                SERVER_NAME: {
                    "type": "http",
                    "url": f"http://127.0.0.1:{self._port}/mcp",
                    "headers": {_HEADER: token},
                    "alwaysLoad": True,
                    "timeout": 24 * 3600 * 1000,
                }
            }
        }
        return token, config

    def detach(self, token: str) -> None:
        self._hosts.pop(token, None)

    def _host(self, ctx: ServerRequestContext[Any, Any]) -> ToolHost:
        host = self._hosts.get(ctx.request.headers.get(_HEADER, "")) if ctx.request else None
        if host is None:
            raise PermissionError("알 수 없는 세션입니다")
        return host

    async def _list_tools(self, ctx: ServerRequestContext[Any, Any], _: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=self._host(ctx).tool_specs())

    async def _call_tool(self, ctx: ServerRequestContext[Any, Any], params: types.CallToolRequestParams) -> types.CallToolResult:
        host = self._host(ctx)
        call_id = str((ctx.meta or {}).get("claudecode/toolUseId", ""))
        result = await host.wait_result(call_id)
        return types.CallToolResult(content=[types.TextContent(type="text", text=result.text)], is_error=result.is_error)
