"""Claude Code를 채팅 모델로 쓴다: `claude -p`와 줄마다 JSON 하나(stream-json)를 주고받는다.

대화 하나가 프로세스 하나다. 사용자의 CLAUDE.md, 메모리, 플러그인, 훅은 읽지 않게 켠다.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import mcp_types as types
import orjson
from langchain_core.exceptions import ModelError

from baton.llm.cli.bridge import SERVER_NAME, Endpoint, ToolBridge, ToolResult
from baton.llm.cli.chat import ChatCli
from baton.llm.cli.errors import Cli, CliExited, CliLimitReached, classify, failure
from baton.llm.cli.process import CliProcess, find_cli, run_once
from baton.llm.cli.session import (
    CallDelta,
    Event,
    Retrying,
    ServerTool,
    Session,
    SessionConfig,
    Text,
    Thinking,
    TurnEnd,
    Usage,
    Waiting,
)
from baton.llm.cli.transcript import Part
from baton.llm.look import Look

CLAUDE = Cli("Claude Code", "Claude", "claude auth login", "BATON_CLAUDE_PATH")
WEB = {"web_search": "WebSearch", "web_fetch": "WebFetch"}
STRUCTURED_TOOL = "StructuredOutput"
MINE = f"mcp__{SERVER_NAME}__"  # 이 앱이 준 도구의 이름 앞에 CLI가 붙이는 글자
MAX_RESULT_CHARS = 200_000


class ChatClaudeCode(ChatCli):
    provider = "claude-code"
    maker = "anthropic"
    web = tuple(WEB)


class ClaudeDriver:
    def __init__(self, path: str, folder: Path, most: int):
        self.path, self.folder, self.most = path, folder, most
        self.bridge = ToolBridge()
        self.windows: dict[str, Any] = {}  # 마지막으로 본 구독 사용량

    def session(self, config: SessionConfig) -> Session:
        return ClaudeSession(config, self)

    def look(self) -> Look:
        _, text = run_once([find_cli(CLAUDE, self.path), "auth", "status", "--json"])
        status = _loads(text)
        if not status:
            return Look(False, "로그인 상태를 확인하지 못함")
        if not status.get("loggedIn"):
            return Look(False, "로그인 필요")
        return Look(True, f"{status.get('planTier') or status.get('authMethod') or ''} 로그인됨".strip())

    async def close(self) -> None:
        await self.bridge.stop()


class ClaudeSession(Session):
    def __init__(self, config: SessionConfig, driver: ClaudeDriver):
        super().__init__(config)
        self._driver = driver
        self._process: CliProcess | None = None
        self._endpoint: Endpoint | None = None
        self._waiting = Waiting()
        self._running: dict[str, tuple[str, dict[str, Any]]] = {}  # CLI가 스스로 실행 중인 도구

    # 도구 다리 ------------------------------------------------

    def tool_specs(self) -> list[types.Tool]:
        return [t.model_copy(update={"meta": {"anthropic/maxResultSizeChars": MAX_RESULT_CHARS}}) for t in self.config.tools]

    async def call_tool(self, name: str, args: dict[str, Any], meta: Mapping[str, Any]) -> ToolResult:
        return await self._waiting.result(str(meta.get("claudecode/toolUseId", "")))

    # 생명주기 ------------------------------------------------

    async def open(self) -> None:
        if self.config.tools:
            self._endpoint = await self._driver.bridge.attach(self)
        self._process = await CliProcess.start(self._argv(), cwd=self._driver.folder)

    def _argv(self) -> list[str]:
        config, web = self.config, [WEB[t] for t in self.config.server_tools]
        argv = [
            find_cli(CLAUDE, self._driver.path), "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose", "--include-partial-messages",
            "--model", config.model,
            "--system-prompt", config.system,
            "--tools", ",".join(web),
            "--strict-mcp-config",
            "--setting-sources", "",
            "--permission-mode", "dontAsk",
            "--no-session-persistence",
            "--disable-slash-commands",
        ]  # fmt: skip
        if config.effort:
            argv += ["--effort", config.effort]
        if self._endpoint:
            server = {
                "type": "http",
                "url": self._endpoint.url,
                "headers": self._endpoint.headers,
                "alwaysLoad": True,
                "timeout": 24 * 3600 * 1000,  # 사람이 승인할 때까지 기다릴 수 있게
            }
            argv += ["--mcp-config", orjson.dumps({"mcpServers": {SERVER_NAME: server}}).decode()]
        if allowed := [*web, *([f"mcp__{SERVER_NAME}"] if config.tools else [])]:
            argv += ["--allowedTools", ",".join(allowed)]
        if config.schema:
            argv += ["--json-schema", orjson.dumps(config.schema).decode()]
        return argv

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.alive

    async def close(self) -> None:
        self._waiting.close()
        if self._process:
            await self._process.close()
        self._driver.bridge.detach(self._endpoint)

    # 입력 ----------------------------------------------------

    async def say(self, parts: Sequence[Part]) -> None:
        assert self._process is not None
        try:
            await self._process.send({"type": "user", "message": {"role": "user", "content": [_block(p) for p in parts]}})
        except OSError as error:
            raise self._ended() from error

    async def answer(self, results: Mapping[str, ToolResult]) -> None:
        for call_id in self.pending:
            self._waiting.give(call_id, results[call_id])
        self.pending = set()

    # 출력 ----------------------------------------------------

    async def turn(self) -> AsyncIterator[Event]:
        assert self._process is not None
        plain = self.config.schema is None
        usage, model = Usage(), self.config.model
        blocks: dict[int, dict[str, Any]] = {}
        texts, reason = 0, None
        while True:
            message = await self._process.read()
            if message is None:
                raise self._ended()
            kind = message.get("type")
            if kind == "stream_event" and not message.get("parent_tool_use_id"):
                event = message["event"]
                match event["type"]:
                    case "message_start":
                        blocks, texts = {}, 0
                        model = event["message"].get("model") or model
                    case "content_block_start":
                        index, block = event["index"], dict(event["content_block"])
                        blocks[index] = {**block, "json": ""}
                        if block["type"] == "text" and plain:
                            texts += 1
                            if texts > 1:
                                yield Text("\n\n")
                        elif _mine(block):
                            yield CallDelta(index, block["id"], block["name"].removeprefix(MINE), "")
                    case "content_block_delta":
                        index, delta = event["index"], event["delta"]
                        block = blocks.get(index, {})
                        if delta["type"] == "text_delta" and delta["text"] and plain:
                            yield Text(delta["text"])
                        elif delta["type"] == "input_json_delta" and delta.get("partial_json"):
                            block["json"] = block.get("json", "") + delta["partial_json"]
                            if _mine(block):
                                yield CallDelta(index, None, None, delta["partial_json"])
                            elif block.get("name") == STRUCTURED_TOOL:
                                yield Text(delta["partial_json"])
                    case "content_block_stop":
                        block = blocks.get(event["index"], {})
                        if block.get("type") == "tool_use":
                            if _mine(block):
                                self.pending.add(block["id"])
                            elif block["name"] != STRUCTURED_TOOL:
                                name = next((ours for ours, theirs in WEB.items() if theirs == block["name"]), block["name"])
                                args = _loads(block["json"])
                                self._running[block["id"]] = (name, args)
                                yield ServerTool(block["id"], name, args)
                    case "message_delta":
                        _count(usage, event.get("usage") or {})
                        reason = event["delta"].get("stop_reason")
                    case "message_stop":
                        if self.pending:
                            self.last_used = time.monotonic()
                            yield TurnEnd("tool_use", model, usage)
                            return
                        if reason == "refusal":
                            raise failure(CLAUDE, "refused")
            elif kind == "user":
                for block in _content(message):
                    if block.get("type") == "tool_result" and block.get("tool_use_id") in self._running:
                        name, args = self._running.pop(block["tool_use_id"])
                        yield ServerTool(block["tool_use_id"], name, args, _flatten(block.get("content")), bool(block.get("is_error")))
            elif kind == "system" and message.get("subtype") == "api_retry":
                yield Retrying()
            elif kind == "system" and message.get("subtype") == "thinking_tokens":
                yield Thinking(int(message.get("estimated_tokens_delta") or 0))
            elif kind == "rate_limit_event":
                self._driver.windows = dict((message.get("rate_limit_info") or {}).get("unifiedWindows") or {})
            elif kind == "result":
                self.last_used = time.monotonic()
                if message.get("is_error") or str(message.get("subtype", "")).startswith("error"):
                    raise self._failure(message)
                yield TurnEnd(str(message.get("stop_reason") or "end_turn"), model, usage, message.get("structured_output"))
                return

    def _ended(self) -> ModelError:
        assert self._process is not None
        stderr = self._process.stderr
        return classify(CLAUDE, stderr) if stderr else CliExited("Claude Code가 답을 마치기 전에 끝났습니다.")

    def _failure(self, message: Mapping[str, Any]) -> ModelError:
        text = str(message.get("result") or "") or "; ".join(map(str, message.get("errors") or [])) or str(message.get("subtype"))
        error = classify(CLAUDE, text)
        rejected = any(w.get("status") == "rejected" for w in self._driver.windows.values() if isinstance(w, Mapping))
        return failure(CLAUDE, "limit", text) if rejected and not isinstance(error, CliLimitReached) else error


def _mine(block: Mapping[str, Any]) -> bool:
    return block.get("type") == "tool_use" and str(block.get("name", "")).startswith(MINE)


def _block(part: Part) -> dict[str, Any]:
    if part["type"] == "text":
        return {"type": "text", "text": part["text"]}
    if part.get("base64"):
        source = {"type": "base64", "media_type": part.get("mime_type", "image/png"), "data": part["base64"]}
    else:
        source = {"type": "url", "url": part["url"]}
    return {"type": "image", "source": source}


def _count(usage: Usage, raw: Mapping[str, Any]) -> None:
    created = raw.get("cache_creation") or {}
    total = raw.get("cache_creation_input_tokens") or 0
    one_hour = created.get("ephemeral_1h_input_tokens") or 0
    usage.input += raw.get("input_tokens") or 0
    usage.cache_read += raw.get("cache_read_input_tokens") or 0
    usage.cache_1h += one_hour
    usage.cache_5m += max(total - one_hour, 0)
    usage.output += raw.get("output_tokens") or 0
    usage.thinking += (raw.get("output_tokens_details") or {}).get("thinking_tokens") or 0


def _loads(text: str) -> dict[str, Any]:
    try:
        value = orjson.loads(text or "{}")
    except orjson.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _content(message: Mapping[str, Any]) -> list[dict[str, Any]]:
    content = (message.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _flatten(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return "" if content is None else str(content)
