"""켜져 있는 CLI 대화 하나. 모델의 한 차례(turn)를 이벤트로 풀어 준다."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import mcp_types as types
import orjson
from langchain_core.exceptions import ModelError, ModelRefusalError

from baton.llm.claude_code.bridge import TOOL_PREFIX, ToolBridge, ToolResult
from baton.llm.claude_code.errors import ClaudeCodeExited, ClaudeCodeLimitReached, classify
from baton.llm.claude_code.process import CliProcess, find_cli

STRUCTURED_TOOL = "StructuredOutput"


@dataclass(frozen=True)
class SessionConfig:
    """세션을 켤 때 정해지는 것들. 하나라도 다르면 다른 세션이다."""

    cli: str
    model: str
    effort: str
    system: str
    tools: tuple[types.Tool, ...] = ()
    server_tools: tuple[str, ...] = ()  # CLI가 스스로 실행하는 도구(WebSearch, WebFetch)
    schema: Mapping[str, Any] | None = None
    cwd: Path = Path()

    @property
    def key(self) -> str:
        parts = [
            self.model,
            self.effort,
            self.system,
            [t.model_dump(mode="json", exclude_none=True) for t in self.tools],
            self.server_tools,
            self.schema,
        ]
        return hashlib.sha256(orjson.dumps(parts, default=str, option=orjson.OPT_SORT_KEYS)).hexdigest()

    def argv(self, mcp_config: Mapping[str, Any]) -> list[str]:
        allowed = [*self.server_tools, *(["mcp__baton"] if self.tools else [])]
        argv = [
            find_cli(self.cli), "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose", "--include-partial-messages",
            "--model", self.model,
            "--system-prompt", self.system or "사용자의 요청에 답하라.",
            "--tools", ",".join(self.server_tools),
            "--strict-mcp-config",
            "--setting-sources", "",
            "--permission-mode", "dontAsk",
            "--no-session-persistence",
            "--disable-slash-commands",
        ]  # fmt: skip
        if self.effort:
            argv += ["--effort", self.effort]
        if self.tools:
            argv += ["--mcp-config", json.dumps(mcp_config)]
        if allowed:
            argv += ["--allowedTools", ",".join(allowed)]
        if self.schema:
            argv += ["--json-schema", json.dumps(self.schema, ensure_ascii=False)]
        return argv


# ── 한 차례 동안 나오는 이벤트 ───────────────────────────────


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class Thinking:
    """생각하는 중. 내용은 오지 않고 대략의 토큰 수만 온다."""

    tokens: int


@dataclass(frozen=True)
class CallDelta:
    """도구 호출. 처음에는 id와 name이, 그 뒤로는 인자 JSON 조각이 온다."""

    index: int
    id: str | None
    name: str | None
    args: str


@dataclass(frozen=True)
class ServerTool:
    """CLI가 스스로 실행한 도구. `output`이 있으면 끝난 것이다."""

    id: str
    name: str
    args: dict[str, Any]
    output: str | None = None
    is_error: bool = False


@dataclass(frozen=True)
class Retrying:
    attempt: int
    reason: str


@dataclass(frozen=True)
class TurnEnd:
    stop_reason: str
    model: str
    usage: Usage
    structured: Any = None


Event = Text | Thinking | CallDelta | ServerTool | Retrying | TurnEnd


@dataclass
class Usage:
    input: int = 0
    cache_read: int = 0
    cache_5m: int = 0
    cache_1h: int = 0
    output: int = 0
    thinking: int = 0

    def add(self, raw: Mapping[str, Any]) -> None:
        created = raw.get("cache_creation") or {}
        total = raw.get("cache_creation_input_tokens") or 0
        one_hour = created.get("ephemeral_1h_input_tokens") or 0
        self.input += raw.get("input_tokens") or 0
        self.cache_read += raw.get("cache_read_input_tokens") or 0
        self.cache_1h += one_hour
        self.cache_5m += max(total - one_hour, 0)
        self.output += raw.get("output_tokens") or 0
        self.thinking += (raw.get("output_tokens_details") or {}).get("thinking_tokens") or 0


@dataclass
class Limits:
    """마지막으로 본 구독 사용량. 화면의 설정에서 보여 준다."""

    windows: dict[str, Any] = field(default_factory=dict)
    seen_at: float = 0.0


class ClaudeSession:
    def __init__(self, config: SessionConfig, bridge: ToolBridge, limits: Limits):
        self.config = config
        self.pending: set[str] = set()  # LangChain이 실행해 주기를 기다리는 도구 호출
        self.last_used = time.monotonic()
        self._bridge = bridge
        self._limits = limits
        self._process: CliProcess | None = None
        self._token = ""
        self._results: dict[str, asyncio.Future[ToolResult]] = {}
        self._running: dict[str, tuple[str, dict[str, Any]]] = {}  # CLI가 스스로 실행 중인 도구

    # ToolHost ------------------------------------------------

    def tool_specs(self) -> list[types.Tool]:
        return list(self.config.tools)

    async def wait_result(self, call_id: str) -> ToolResult:
        return await asyncio.shield(self._slot(call_id))

    def _slot(self, call_id: str) -> asyncio.Future[ToolResult]:
        if call_id not in self._results:
            self._results[call_id] = asyncio.get_running_loop().create_future()
        return self._results[call_id]

    # 생명주기 ------------------------------------------------

    async def open(self) -> None:
        mcp_config: dict[str, Any] = {}
        if self.config.tools:
            await self._bridge.start()
            self._token, mcp_config = self._bridge.attach(self)
        try:
            self._process = await CliProcess.start(self.config.argv(mcp_config), cwd=self.config.cwd)
        except BaseException:
            self._bridge.detach(self._token)
            raise

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.alive

    async def close(self) -> None:
        for slot in self._results.values():
            if not slot.done():
                slot.set_result(ToolResult("대화가 끝나 실행하지 않았습니다.", True))
        if self._process:
            await self._process.close()
        self._bridge.detach(self._token)

    # 입력 ----------------------------------------------------

    async def say(self, content: Sequence[Mapping[str, Any]]) -> None:
        assert self._process is not None
        try:
            await self._process.send({"type": "user", "message": {"role": "user", "content": list(content)}})
        except OSError as error:
            raise classify(self._process.stderr) if self._process.stderr else ClaudeCodeExited(str(error)) from error

    def answer(self, results: Mapping[str, ToolResult]) -> None:
        """기다리던 도구 호출에 결과를 준다. CLI는 이어서 다음 차례를 시작한다."""
        for call_id in self.pending:
            slot = self._slot(call_id)
            if not slot.done():
                slot.set_result(results[call_id])
        self.pending = set()

    # 출력 ----------------------------------------------------

    async def turn(self) -> AsyncIterator[Event]:
        """모델이 말을 마치거나 이 앱의 도구를 부를 때까지의 이벤트.

        구조화 출력을 요청했으면 그 JSON만 `Text`로 낸다. 그 앞에 덧붙인 말이 섞이면 JSON으로 읽을 수 없기 때문이다.
        """
        assert self._process is not None
        plain = self.config.schema is None
        usage, model = Usage(), self.config.model
        blocks: dict[int, dict[str, Any]] = {}
        texts, reason = 0, None
        while True:
            message = await self._process.read()
            if message is None:
                stderr = self._process.stderr
                raise classify(stderr) if stderr else ClaudeCodeExited("Claude Code가 답을 마치기 전에 끝났습니다.")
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
                        elif self._mine(block):
                            yield CallDelta(index, block["id"], block["name"].removeprefix(TOOL_PREFIX), "")
                    case "content_block_delta":
                        index, delta = event["index"], event["delta"]
                        block = blocks.get(index, {})
                        if delta["type"] == "text_delta" and delta["text"] and plain:
                            yield Text(delta["text"])
                        elif delta["type"] == "input_json_delta" and delta.get("partial_json"):
                            block["json"] = block.get("json", "") + delta["partial_json"]
                            if self._mine(block):
                                yield CallDelta(index, None, None, delta["partial_json"])
                            elif block.get("name") == STRUCTURED_TOOL:
                                yield Text(delta["partial_json"])
                    case "content_block_stop":
                        block = blocks.get(event["index"], {})
                        if block.get("type") == "tool_use":
                            if self._mine(block):
                                self.pending.add(block["id"])
                            elif block["name"] != STRUCTURED_TOOL:
                                args = _loads(block["json"])
                                self._running[block["id"]] = (block["name"], args)
                                yield ServerTool(block["id"], block["name"], args)
                    case "message_delta":
                        usage.add(event.get("usage") or {})
                        reason = event["delta"].get("stop_reason")
                    case "message_stop":
                        if self.pending:
                            self.last_used = time.monotonic()
                            yield TurnEnd("tool_use", model, usage)
                            return
                        if reason == "refusal":
                            raise ModelRefusalError("모델이 안전 정책 때문에 답하지 않았습니다.")
            elif kind == "user":
                for block in _content(message):
                    if block.get("type") == "tool_result" and block.get("tool_use_id") in self._running:
                        name, args = self._running.pop(block["tool_use_id"])
                        yield ServerTool(block["tool_use_id"], name, args, _flatten(block.get("content")), bool(block.get("is_error")))
            elif kind == "system" and message.get("subtype") == "api_retry":
                yield Retrying(int(message.get("attempt") or 1), str(message.get("error") or message.get("error_status") or ""))
            elif kind == "system" and message.get("subtype") == "thinking_tokens":
                yield Thinking(int(message.get("estimated_tokens_delta") or 0))
            elif kind == "rate_limit_event":
                self._note_limits(message.get("rate_limit_info") or {})
            elif kind == "result":
                self.last_used = time.monotonic()
                if message.get("is_error") or str(message.get("subtype", "")).startswith("error"):
                    raise self._failure(message)
                yield TurnEnd(str(message.get("stop_reason") or "end_turn"), model, usage, message.get("structured_output"))
                return

    @staticmethod
    def _mine(block: Mapping[str, Any]) -> bool:
        return block.get("type") == "tool_use" and str(block.get("name", "")).startswith(TOOL_PREFIX)

    def _note_limits(self, info: Mapping[str, Any]) -> None:
        self._limits.windows = dict(info.get("unifiedWindows") or {})
        self._limits.seen_at = time.time()

    def _failure(self, message: Mapping[str, Any]) -> ModelError:
        text = str(message.get("result") or "") or "; ".join(map(str, message.get("errors") or [])) or str(message.get("subtype"))
        error = classify(text)
        rejected = any(w.get("status") == "rejected" for w in self._limits.windows.values() if isinstance(w, Mapping))
        if rejected and not isinstance(error, ClaudeCodeLimitReached):
            return ClaudeCodeLimitReached(f"Claude 구독 사용 한도에 닿았습니다. ({text})")
        return error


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
