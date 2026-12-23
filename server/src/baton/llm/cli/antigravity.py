"""Antigravity(Google 구독)를 채팅 모델로 쓴다: `agy`와 줄마다 JSON 하나(stream-json)를 주고받는다.

대화 하나가 프로세스 하나이고, 저마다 폴더를 하나 쓴다. 그 폴더에 적은 에이전트 파일이 지시문과 도구를 정한다. CLI가 갖춘 도구
(명령, 파일)는 주지 않고 권한으로도 막는다.

다른 CLI와 다른 점이 셋 있다.

- 도구를 한 번에 하나씩만 부르고, 그림은 받지 못한다.
- 10KB가 넘는 도구 결과는 가운데를 잘라 낸다. 그래서 긴 결과는 쪽을 나눠 주고, 나머지를 읽는 도구(`read_rest`)를 함께 준다.
- 대화를 늘 저장한다. 사용자의 대화 목록이 어지러워지지 않게, 바톤이 만든 대화는 끝나면 그 번호만 골라 지운다. 그래도
  CLI가 남기는 작은 기록 폴더(`~/.gemini/antigravity-cli/brain/<번호>`)는 그대로 있다. 사용자의 폴더라 바톤이 손대지 않는다.
"""

from __future__ import annotations

import asyncio
import re
import secrets
import shutil
import time
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mcp_types as types
import orjson
from langchain_core.exceptions import ModelError

from baton.domain.effort import LEVELS, Efforts
from baton.llm.cli.bridge import SERVER_NAME, Endpoint, ToolBridge, ToolResult
from baton.llm.cli.chat import ChatCli
from baton.llm.cli.errors import Cli, CliExited, classify
from baton.llm.cli.process import CliProcess, find_cli, run_once
from baton.llm.cli.session import (
    CallDelta,
    Event,
    Retrying,
    ServerTool,
    Session,
    SessionConfig,
    Text,
    TurnEnd,
    Usage,
    Waiting,
)
from baton.llm.cli.transcript import Part
from baton.llm.look import Look, ModelInfo

ANTIGRAVITY = Cli("Antigravity", "Antigravity", "agy login", "BATON_ANTIGRAVITY_PATH")
WEB = {"web_search": "search_web"}
FINISH = "finish"  # 정한 모양(JSON)으로 답을 내는 도구
MINE = f"mcp_{SERVER_NAME}_"  # 이 앱이 준 도구의 이름 앞에 CLI가 붙이는 글자
ID_FILE = "conversation"
SLUG = re.compile(rf"(.+?)(?:-({'|'.join(LEVELS)}))?")  # 모델 목록은 이름 끝에 생각하는 정도를 붙여 나온다. 예: gemini-helium-low
NO_IMAGE = "(그림이 하나 있었지만 이 모델에는 그림을 전할 수 없어 뺐다.)"

AGENT = """---
name: baton
description: 바톤이 맡긴 일을 하는 에이전트
tools: {tools}
mcpServers: {servers}
excludeDefaultComponents: true
mainAgent: true
subagent: false
---

{system}
"""
SETTINGS = {
    "permissions": {
        "allow": [f"mcp({SERVER_NAME}/*)"],  # 승인은 LangGraph 쪽 미들웨어가 받는다
        "deny": ["command(*)", "read_file(*)", "write_file(*)", "read_url(*)"],
    }
}

# 도구를 부른 뒤 다음 줄을 기다리는 시간(초). 보통은 곧바로 온다. 오지 않아도 부른 도구부터 실행하면 되므로 끝없이 기다리지 않는다
SILENT = 1.0

PAGE = 9_000  # 도구 결과 한 쪽의 크기(바이트)
REST = types.Tool(
    name="read_rest",
    description="길어서 나눠 준 도구 결과의 나머지 쪽을 읽는다. 읽을 쪽이 여럿이면 한 번에 모두 부른다.",
    input_schema={
        "type": "object",
        "properties": {
            "result": {"type": "string", "description": "나눠 준 결과의 이름. 예: r1"},
            "page": {"type": "integer", "description": "읽을 쪽"},
        },
        "required": ["result", "page"],
    },
    annotations=types.ToolAnnotations(read_only_hint=True),
)


class ChatAntigravity(ChatCli):
    provider = "antigravity"
    maker = "google_genai"
    web = tuple(WEB)
    images = False


class AntigravityDriver:
    def __init__(self, path: str, folder: Path, most: int):
        self.path, self.folder, self.most = path, folder, most
        self.bridge = ToolBridge()
        self._swept = False

    def session(self, config: SessionConfig) -> Session:
        return AntigravitySession(config, self)

    def look(self) -> Look:
        _, text = run_once([find_cli(ANTIGRAVITY, self.path), "models"])
        found: dict[str, list[str]] = {}
        for line in text.splitlines():
            if "\t" in line and (slug := SLUG.fullmatch(line.split("\t")[0])):
                found.setdefault(slug[1], []).append(slug[2] or "")
        # 모델마다 첫 줄이 기본 단계다. 단계 없이 켜면 CLI가 그것을 쓴다
        models = tuple(ModelInfo(name, Efforts.of(levels, levels[0])) for name, levels in found.items())
        return Look(True, "로그인됨", models) if models else Look(False, "로그인 필요")

    async def close(self) -> None:
        await self.bridge.stop()

    def new_folder(self) -> Path:
        """대화 하나가 쓸 빈 폴더. 처음 부를 때, 서버가 갑자기 꺼져 지우지 못한 것부터 치운다."""
        if not self._swept:
            self._swept = True
            if self.folder.exists():
                self.forget(self.folder.iterdir())
        folder = self.folder / secrets.token_hex(6)
        folder.mkdir(parents=True)
        return folder

    def forget(self, folders: Iterable[Path]) -> None:
        """이 폴더들에서 나눈 대화를 CLI의 저장소에서 지우고 폴더도 지운다."""
        folders = list(folders)
        ids = [(f / ID_FILE).read_text("utf-8") for f in folders if (f / ID_FILE).exists()]
        if ids:
            run_once([find_cli(ANTIGRAVITY, self.path), "conversations", "clean", "--yes", *ids])
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)


@dataclass(frozen=True)
class _Call:
    """모델이 부른 도구. 번호가 함께 오지 않아 직접 붙인다."""

    id: str
    name: str
    args: dict[str, Any]


class AntigravitySession(Session):
    def __init__(self, config: SessionConfig, driver: AntigravityDriver):
        super().__init__(config)
        self._driver = driver
        self._folder: Path | None = None
        self._process: CliProcess | None = None
        self._endpoint: Endpoint | None = None
        self._reader: asyncio.Task[None] | None = None
        self._inbox: asyncio.Queue[dict[str, Any] | _Call | None] = asyncio.Queue()
        self._waiting = Waiting()
        self._long: dict[str, list[str]] = {}  # 나눠 준 도구 결과

    # 도구 다리 ------------------------------------------------

    def tool_specs(self) -> list[types.Tool]:
        return [*self.config.tools, REST]

    async def call_tool(self, name: str, args: dict[str, Any], meta: Mapping[str, Any]) -> ToolResult:
        if name == REST.name:
            pages, page = self._long.get(str(args.get("result")), []), args.get("page")
            if not isinstance(page, int) or not 1 <= page <= len(pages):
                return ToolResult("그런 쪽은 없다.", True)
            return ToolResult(f"({page}/{len(pages)}쪽)\n{pages[page - 1]}")
        call = _Call(f"call_{secrets.token_hex(8)}", name, args)
        self._inbox.put_nowait(call)
        return self._fit(await self._waiting.result(call.id))

    def _fit(self, result: ToolResult) -> ToolResult:
        pages = _pages(result.text)
        if len(pages) < 2:
            return result
        name = f"r{len(self._long) + 1}"
        self._long[name] = pages
        note = f'길어서 {len(pages)}쪽으로 나눴다. 이것은 1쪽이다. 나머지가 필요하면 {REST.name}(result="{name}", page=2…{len(pages)})로 읽어라.'
        return ToolResult(f"{pages[0]}\n\n[{note}]", result.is_error)

    # 생명주기 ------------------------------------------------

    async def open(self) -> None:
        cli = find_cli(ANTIGRAVITY, self._driver.path)
        if self.config.tools:
            self._endpoint = await self._driver.bridge.attach(self)
        self._folder = await asyncio.to_thread(self._driver.new_folder)
        argv = [cli, *await asyncio.to_thread(self._prepare, self._folder)]
        self._process = await CliProcess.start(argv, cwd=self._folder)
        self._reader = asyncio.create_task(self._read(self._process, self._folder), name="baton-antigravity")

    def _prepare(self, folder: Path) -> list[str]:
        """폴더에 에이전트와 설정을 적고, 그것을 쓰는 인자를 돌려준다."""
        config = self.config
        tools = [WEB[t] for t in config.server_tools] + ([FINISH] if config.schema else [])
        servers = []
        if self._endpoint:
            server = {
                "name": SERVER_NAME,
                "serverUrl": self._endpoint.url,
                "headers": self._endpoint.headers,
                "timeoutSeconds": -1,  # 사람이 승인할 때까지 기다릴 수 있게
                "tools": {t.name: {"eager": True} for t in self.tool_specs()},
            }
            servers.append(server)
        agent = AGENT.format(tools=orjson.dumps(tools).decode(), servers=orjson.dumps(servers).decode(), system=config.system)
        (folder / ".agents" / "agents").mkdir(parents=True)
        (folder / ".agents" / "agents" / "baton.md").write_text(agent, "utf-8", newline="\n")
        (folder / "settings.json").write_bytes(orjson.dumps(SETTINGS))
        argv = [
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--agent", "baton",
            "--model", config.model,
            "--settings", str(folder / "settings.json"),
            "--no-server",
            "--disable-slash-commands",
        ]  # fmt: skip
        if config.effort:
            argv += ["--effort", config.effort]
        if config.schema:
            (folder / "schema.json").write_bytes(orjson.dumps(config.schema))
            argv += ["--json-schema", str(folder / "schema.json")]
        return argv

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.alive

    async def close(self) -> None:
        self._waiting.close()
        if self._process:
            await self._process.close()
        if self._reader:
            await self._reader
        self._driver.bridge.detach(self._endpoint)
        if self._folder:
            await asyncio.to_thread(self._driver.forget, [self._folder])

    async def _read(self, process: CliProcess, folder: Path) -> None:
        try:
            while (line := await process.read()) is not None:
                if line.get("event") == "init":
                    await asyncio.to_thread((folder / ID_FILE).write_text, str(line["conversation_id"]), "utf-8")
                self._inbox.put_nowait(line)
        finally:
            self._inbox.put_nowait(None)

    # 입력 ----------------------------------------------------

    async def say(self, parts: Sequence[Part]) -> None:
        assert self._process is not None
        text = "\n\n".join(p["text"] if p["type"] == "text" else NO_IMAGE for p in parts)
        try:
            await self._process.send({"event": "user", "message": {"content": text}})
        except OSError as error:
            raise self._ended() from error

    async def answer(self, results: Mapping[str, ToolResult]) -> None:
        for call_id in self.pending:
            self._waiting.give(call_id, results[call_id])
        self.pending = set()

    # 출력 ----------------------------------------------------

    async def turn(self) -> AsyncIterator[Event]:
        model, plain = self.config.model, self.config.schema is None
        usage, started, speaker = Usage(), 0, None
        while True:
            try:
                line = await asyncio.wait_for(self._inbox.get(), SILENT if self.pending else None)
            except TimeoutError:
                break
            if line is None:
                raise self._ended()
            if isinstance(line, _Call):
                yield CallDelta(len(self.pending), line.id, line.name, orjson.dumps(line.args).decode())
                self.pending.add(line.id)
            elif step := line.get("step_update"):
                name, done = str(step.get("tool_name", "")), step["state"] == "DONE"
                _count(usage, step.get("usage") or {})
                if step["step_type"] == "agent_response":
                    if plain and (text := step.get("text_delta")):
                        if speaker not in (None, step["step_index"]):  # 검색을 하고 나서 이어 하는 말
                            yield Text("\n\n")
                        speaker = step["step_index"]
                        yield Text(text)
                elif step["step_type"] == "error_message":  # 모델 서버가 답하지 못했다. CLI가 스스로 다시 부른다
                    yield Retrying()
                elif name.startswith(MINE) and name != MINE + REST.name:
                    started += not done
                elif name in WEB.values():
                    args = (step.get("tool_info") or {}).get("parameters") or {}
                    found = (step.get("tool_info") or {}).get("output") or ""
                    yield ServerTool(f"web_{step['step_index']}", "web_search", args, found if done else None, step["state"] == "ERROR")
            elif result := line.get("result"):
                self.last_used = time.monotonic()
                if result["status"] != "SUCCESS":
                    raise classify(ANTIGRAVITY, str(result.get("error") or result["status"]))
                if not plain:
                    value = result.get("structured_output")
                    yield Text(str(result.get("response") or "") if value is None else orjson.dumps(value).decode())
                yield TurnEnd("end_turn", model, usage)
                return
            if self.pending and started >= len(self.pending):  # 부른 도구의 기록까지 왔으면 모델의 이번 답은 끝났다
                break
        self.last_used = time.monotonic()
        yield TurnEnd("tool_use", model, usage)

    def _ended(self) -> ModelError:
        stderr = self._process.stderr if self._process else ""
        return classify(ANTIGRAVITY, stderr) if stderr else CliExited("Antigravity가 답을 마치기 전에 끝났습니다.")


def _pages(text: str) -> list[str]:
    """글자가 쪼개지지 않게 바이트 수로 나눈다."""
    data, pages = text.encode(), []
    while data:
        page = data[:PAGE].decode("utf-8", "ignore")  # 끝에서 반만 들어온 글자는 다음 쪽으로 넘긴다
        pages.append(page)
        data = data[len(page.encode()) :]
    return pages


def _count(usage: Usage, raw: Mapping[str, Any]) -> None:
    usage.input += raw.get("input_tokens") or 0
    usage.cache_read += raw.get("cache_read_tokens") or 0
    usage.output += raw.get("output_tokens") or 0
    usage.thinking += raw.get("thinking_tokens") or 0
