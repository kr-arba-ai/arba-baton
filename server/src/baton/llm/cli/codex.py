"""Codex(ChatGPT 구독)를 채팅 모델로 쓴다: `codex app-server`와 줄마다 JSON-RPC 메시지 하나를 주고받는다.

프로세스 하나가 대화(thread)를 여러 개 들고 있다. 대화는 디스크에 남기지 않는다(`ephemeral`).

Codex는 원래 셸, 플러그인, 앱을 갖춘 코딩 에이전트다. 그대로 쓰면 승인과 기록을 비켜 가고, 그 설명만으로 입력이 4만 토큰을 넘는다.
그래서 바톤의 대화에서만 모두 끈다. 사용자의 `~/.codex` 설정은 읽기만 하고 고치지 않는다.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import re
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import orjson
from langchain_core.exceptions import ModelError

from baton.domain.effort import Efforts
from baton.llm.cli.bridge import ToolResult
from baton.llm.cli.chat import ChatCli
from baton.llm.cli.errors import Cli, CliExited, Kind, classify, failure
from baton.llm.cli.process import CliProcess, find_cli, run_once
from baton.llm.cli.session import CallDelta, Event, Retrying, ServerTool, Session, SessionConfig, Text, TurnEnd, Usage
from baton.llm.cli.transcript import Part
from baton.llm.look import Look, ModelInfo

log = logging.getLogger(__name__)

CODEX = Cli("Codex", "ChatGPT", "codex login", "BATON_CODEX_PATH")
WEB = ("web_search",)

# 모델 설명서(카탈로그)에서 바꾸는 값. 원래는 도구를 JavaScript로 묶어 부르게 되어 있어(code mode) 호출이 언제 끝났는지 알 수 없고,
# 도구를 기다리는 동안에도 모델을 되풀이해 부른다. 여느 모델처럼 도구를 하나씩 골라 부르게 한다
PLAIN = {
    "tool_mode": "direct",
    "use_responses_lite": False,  # True면 한 번에 도구를 하나만 부른다
    "multi_agent_version": None,
    "experimental_supported_tools": [],
    "supports_search_tool": False,
    "apply_patch_tool_type": None,
    "shell_type": "disabled",
    "include_apps_usage_instructions": False,
    "include_plugin_usage_instructions": False,
    "include_skills_usage_instructions": False,
    "truncation_policy": {"mode": "tokens", "limit": 100_000},  # 긴 도구 결과의 가운데를 말없이 잘라 내지 않게
}
# 대화마다 끄는 기능. 이 버전에 없는 이름은 주지 않는다
FEATURES = (
    "apps", "browser_use", "computer_use", "goals", "hooks", "image_generation", "in_app_browser", "memories", "model_catalog_in_context",
    "multi_agent", "plugins", "shell_tool", "sleep_tool", "tool_suggest", "unified_exec", "view_image", "workspace_dependencies",
)  # fmt: skip
# 대화마다 끄는 설정. 사용자가 적어 둔 지시와, 차례가 끝날 때마다 실행하는 프로그램(notify)이 바톤의 일에 끼어들지 않게 한다
QUIET = {
    "developer_instructions": "",
    "include_apps_instructions": False,
    "include_collaboration_mode_instructions": False,
    "include_environment_context": False,
    "include_permissions_instructions": False,
    "notify": [],
    "project_doc_max_bytes": 0,
    "skills.include_instructions": False,
}

# 도구를 부른 뒤 다음 메시지를 기다리는 시간(초)
LATE = 0.1  # 모델이 답을 마쳤다. 같은 답에서 부른 다른 도구가 뒤늦게 올 수 있어 잠깐만 더 본다
SILENT = 30.0  # 마쳤다는 신호가 오지 않는다. 여기까지 부른 도구부터 실행해도 되므로 끝없이 기다리지 않는다

KINDS: dict[str, Kind] = {
    "unauthorized": "login",
    "usageLimitExceeded": "limit",
    "sessionBudgetExceeded": "limit",
    "contextWindowExceeded": "long",
    "modelNotFound": "model",
    "cyberPolicy": "refused",
    "bioPolicy": "refused",
    "misalignmentPolicyViolation": "refused",
    "rateLimitExceeded": "busy",
    "serverOverloaded": "busy",
    "internalServerError": "busy",
    "httpConnectionFailed": "busy",
    "responseStreamConnectionFailed": "busy",
    "responseStreamDisconnected": "busy",
    "responseTooManyFailedAttempts": "busy",
}

Message = dict[str, Any]


class ChatCodex(ChatCli):
    provider = "codex"
    maker = "openai"
    web = WEB


class CodexDriver:
    def __init__(self, path: str, folder: Path, most: int):
        self.path, self.most = path, most
        self.server = CodexServer(path, folder)

    def session(self, config: SessionConfig) -> Session:
        return CodexSession(config, self.server)

    def look(self) -> Look:
        cli = find_cli(CODEX, self.path)
        code, text = run_once([cli, "login", "status"])
        if code != 0:
            return Look(False, "로그인 필요" if code > 0 else "로그인 상태를 확인하지 못함")
        models = tuple(ModelInfo(m["slug"], _efforts(m)) for m in _catalog(cli) if m.get("visibility") == "list")
        return Look(True, "ChatGPT 로그인됨" if "ChatGPT" in text else "API 키로 로그인됨", models)

    async def close(self) -> None:
        await self.server.stop()


class CodexServer:
    """`codex app-server` 프로세스 하나. 처음 쓸 때 켜고, 받은 메시지를 대화마다 나눠 준다."""

    def __init__(self, path: str, folder: Path):
        self.folder = folder
        self.bare: dict[str, Any] = {}  # 대화를 만들 때마다 주는 설정
        self._path = path
        self._process: CliProcess | None = None
        self._reader: asyncio.Task[None] | None = None
        self._starting = asyncio.Lock()
        self._numbers = itertools.count(1)
        self._asked: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._threads: dict[str, asyncio.Queue[Message | None]] = {}

    async def start(self) -> None:
        async with self._starting:
            if self._process and self._process.alive:
                return
            try:
                await self._launch()
            except BaseException:
                await self.stop()
                raise

    async def _launch(self) -> None:
        cli = find_cli(CODEX, self._path)
        catalog = self.folder / "models.json"
        await asyncio.to_thread(_write_catalog, cli, catalog)
        # 값은 따옴표 없이 준다. npm이 만든 codex.cmd를 거치면 따옴표가 깨진다
        argv = [cli, "app-server", "-c", f"model_catalog_json={catalog.as_posix()}"]
        self._process = await CliProcess.start(argv, cwd=self.folder)
        self._reader = asyncio.create_task(self._read(self._process), name="baton-codex")
        about = {"name": "baton", "title": "Baton", "version": "1"}
        await self.ask("initialize", {"clientInfo": about, "capabilities": {"experimentalApi": True}})
        await self.send({"method": "initialized"})
        known = {f["name"] for f in (await self.ask("experimentalFeature/list", {"limit": 500}))["data"]}
        servers = (await self.ask("config/read", {"includeLayers": False}))["config"].get("mcp_servers") or {}
        self.bare = (
            QUIET
            | {f"features.{name}": False for name in FEATURES if name in known}
            | {f"mcp_servers.{name}.enabled": False for name in servers}
        )

    async def stop(self) -> None:
        if self._process:
            await self._process.close()
        if self._reader:
            await self._reader

    # 대화 ----------------------------------------------------

    def join(self, thread: str, inbox: asyncio.Queue[Message | None]) -> None:
        self._threads[thread] = inbox

    def knows(self, thread: str) -> bool:
        return thread in self._threads

    async def leave(self, thread: str, turn: str) -> None:
        """대화를 끝낸다. 답은 기다리지 않는다."""
        if self._threads.pop(thread, None) is None:
            return
        with contextlib.suppress(OSError):
            if turn:
                await self.send({"id": next(self._numbers), "method": "turn/interrupt", "params": {"threadId": thread, "turnId": turn}})
            await self.send({"id": next(self._numbers), "method": "thread/unsubscribe", "params": {"threadId": thread}})

    # 메시지 --------------------------------------------------

    async def send(self, message: Message) -> None:
        assert self._process is not None
        await self._process.send(message)

    async def ask(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        number = next(self._numbers)
        answer: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._asked[number] = answer
        try:
            await self.send({"id": number, "method": method, "params": params})
            return await answer
        except OSError as error:
            raise self.ended() from error
        finally:
            self._asked.pop(number, None)

    async def _read(self, process: CliProcess) -> None:
        try:
            while (message := await process.read()) is not None:
                await self._route(message)
        finally:  # 프로세스가 끝났다. 기다리는 쪽이 모두 알게 한다
            for answer in self._asked.values():
                if not answer.done():
                    answer.set_exception(self.ended())
            for inbox in self._threads.values():
                inbox.put_nowait(None)
            self._threads.clear()

    async def _route(self, message: Message) -> None:
        if "method" not in message:
            self._settle(message)
            return
        inbox = self._threads.get((message.get("params") or {}).get("threadId", ""))
        if inbox is not None and ("id" not in message or message["method"] == "item/tool/call"):
            inbox.put_nowait(message)
        elif "id" in message:  # 들어줄 수 없는 물음. 답하지 않으면 Codex가 계속 기다린다
            with contextlib.suppress(OSError):
                await self.send({"id": message["id"], "error": {"code": -32601, "message": "바톤은 이 요청을 처리하지 않습니다"}})

    def _settle(self, message: Message) -> None:
        answer = self._asked.get(message.get("id", 0))
        if answer is None or answer.done():
            return
        if error := message.get("error"):
            answer.set_exception(classify(CODEX, str(error.get("message"))))
        else:
            answer.set_result(message.get("result") or {})

    def ended(self) -> ModelError:
        stderr = self._process.stderr if self._process else ""
        return CliExited(f"Codex가 답을 마치기 전에 끝났습니다. {stderr[-500:]}".strip())


class CodexSession(Session):
    def __init__(self, config: SessionConfig, server: CodexServer):
        super().__init__(config)
        self._server = server
        self._inbox: asyncio.Queue[Message | None] = asyncio.Queue()
        self._thread = self._turn = ""
        self._calls: dict[str, Any] = {}  # 도구 호출의 id → 답할 JSON-RPC 번호
        self._answered = False  # 모델이 이번 답을 다 썼는지

    @property
    def alive(self) -> bool:
        return self._server.knows(self._thread)

    async def open(self) -> None:
        await self._server.start()
        tools = [
            {"type": "function", "name": t.name, "description": t.description, "inputSchema": t.input_schema} for t in self.config.tools
        ]
        started = await self._server.ask(
            "thread/start",
            {
                "model": self.config.model,
                "baseInstructions": self.config.system,
                "dynamicTools": tools,
                "config": self._server.bare | {"web_search": "live" if self.config.server_tools else "disabled"},
                "cwd": str(self._server.folder),
                "environments": [],
                "sandbox": "read-only",
                "approvalPolicy": "never",
                "ephemeral": True,
                "experimentalRawEvents": True,
            },
        )
        self._thread = started["thread"]["id"]
        self._server.join(self._thread, self._inbox)

    async def close(self) -> None:
        await self._server.leave(self._thread, self._turn)

    # 입력 ----------------------------------------------------

    async def say(self, parts: Sequence[Part]) -> None:
        asked: dict[str, Any] = {"threadId": self._thread, "input": [_input(p) for p in parts]}
        if self.config.effort:
            asked["effort"] = self.config.effort
        if self.config.schema:
            asked["outputSchema"] = self.config.schema
        self._answered = False
        self._turn = (await self._server.ask("turn/start", asked))["turn"]["id"]

    async def answer(self, results: Mapping[str, ToolResult]) -> None:
        for call_id in self.pending:
            result = results[call_id]
            answer = {"contentItems": [{"type": "inputText", "text": result.text}], "success": not result.is_error}
            await self._server.send({"id": self._calls.pop(call_id), "result": answer})
        self.pending, self._answered = set(), False

    # 출력 ----------------------------------------------------

    async def turn(self) -> AsyncIterator[Event]:
        usage, speaking, texts = Usage(), True, 0
        while True:
            message = await self._next()
            if message is None:
                self.last_used = time.monotonic()
                yield TurnEnd("tool_use", self.config.model, usage)
                return
            method, params = message["method"], message["params"]
            item = params.get("item") or {}
            if method == "item/started" and item["type"] == "agentMessage":
                # 구조화 출력이면 마지막 답만 JSON이다. 일하면서 하는 말(commentary)은 뺀다
                speaking = self.config.schema is None or item.get("phase") != "commentary"
                texts += speaking
                if speaking and texts > 1:
                    yield Text("\n\n")
            elif method == "item/agentMessage/delta" and speaking:
                yield Text(params["delta"])
            elif method in ("item/started", "item/completed") and item["type"] == "webSearch":
                done = method == "item/completed"
                yield ServerTool(item["id"], "web_search", {"query": item.get("query") or ""}, _found(item) if done else None)
            elif method == "item/tool/call":
                call_id = params["callId"]
                yield CallDelta(len(self.pending), call_id, params["tool"], orjson.dumps(params["arguments"] or {}).decode())
                self._calls[call_id] = message["id"]
                self.pending.add(call_id)
            elif method == "rawResponse/completed":
                self._answered = True
                _count(usage, params.get("usage") or {})
            elif method == "error" and params.get("willRetry"):
                yield Retrying()
            elif method == "turn/completed":
                self.last_used, self._turn = time.monotonic(), ""
                if params["turn"]["status"] != "completed":
                    raise _failure(params["turn"].get("error") or {})
                yield TurnEnd("end_turn", self.config.model, usage)
                return

    async def _next(self) -> Message | None:
        """다음 메시지. 모델이 도구를 부르고 답을 마쳤으면 None."""
        try:
            message = await asyncio.wait_for(self._inbox.get(), (LATE if self._answered else SILENT) if self.pending else None)
        except TimeoutError:
            return None
        if message is None:
            raise self._server.ended()
        return message


def _catalog(cli: str) -> list[dict[str, Any]]:
    """이 계정에서 쓸 수 있는 모델과 그 설명. 짧은 주소 하나를 읽는 명령이라 모델을 부르지 않는다."""
    _, text = run_once([cli, "debug", "models"])
    with contextlib.suppress(orjson.JSONDecodeError, KeyError, TypeError):
        return list(orjson.loads(text)["models"])
    return []


def _efforts(model: Mapping[str, Any]) -> Efforts:
    """`ultra`, `persistent`처럼 깊이가 아니라 일하는 방식을 바꾸는 것은 `Efforts`가 모르는 이름이라 저절로 빠진다."""
    levels = [level["effort"] for level in model.get("supported_reasoning_levels") or []]
    return Efforts.of(levels, model.get("default_reasoning_level"))


def _write_catalog(cli: str, path: Path) -> None:
    models = _catalog(cli)
    if not models:
        raise CliExited("Codex의 모델 목록을 읽지 못했습니다. `codex debug models`가 되는지 확인해 주세요.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orjson.dumps({"models": [m | PLAIN for m in models]}))


def _input(part: Part) -> dict[str, Any]:
    if part["type"] == "text":
        return {"type": "text", "text": part["text"]}
    url = part.get("url") or f"data:{part.get('mime_type', 'image/png')};base64,{part['base64']}"
    return {"type": "image", "url": url}


def _found(item: Mapping[str, Any]) -> str:
    """검색 결과를 화면에 보여 줄 글로 바꾼다."""
    results = [r for r in item.get("results") or [] if isinstance(r, dict)]
    return "\n".join(dict.fromkeys(str(r.get("title") or r.get("domain") or "") for r in results)).strip()


def _count(usage: Usage, raw: Mapping[str, Any]) -> None:
    cached, written = raw.get("cachedInputTokens") or 0, raw.get("cacheWriteInputTokens") or 0
    usage.input += max((raw.get("inputTokens") or 0) - cached - written, 0)
    usage.cache_read += cached
    usage.cache_5m += written
    usage.output += raw.get("outputTokens") or 0
    usage.thinking += raw.get("reasoningOutputTokens") or 0


def _failure(error: Mapping[str, Any]) -> ModelError:
    info, text = error.get("codexErrorInfo"), str(error.get("message") or "")
    name = info if isinstance(info, str) else next(iter(info or {}), "")
    if re.search("SpendLimitExceeded$", name):
        return failure(CODEX, "limit", text)
    return failure(CODEX, KINDS[name], text) if name in KINDS else classify(CODEX, text)
