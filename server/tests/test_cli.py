"""구독으로 쓰는 CLI 셋. 진짜 대신 같은 규약으로 말하는 `fake_*.py`를 띄워서, 셋이 LangChain 쪽에서 똑같이 보이는지 확인한다."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from functools import reduce
from operator import add as join
from pathlib import Path
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain.agents.structured_output import ProviderStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict

from baton import procs
from baton.config import Settings
from baton.graph.middleware.timeline import server_tools
from baton.llm.cli.errors import CliExited, CliLimitReached, CliLoginRequired
from baton.llm.errors import outage
from baton.llm.registry import ModelRegistry

HERE = Path(__file__).parent
MODELS = {"claude-code": "claude-haiku-5-5", "codex": "gpt-6-luna", "antigravity": "gemini-helium"}
codex = pytest.mark.parametrize("rig", ["codex"], indirect=True)
antigravity = pytest.mark.parametrize("rig", ["antigravity"], indirect=True)


@tool
def add(a: int, b: int) -> int:
    """더한다."""
    return a + b


@tool
def read_note() -> str:
    """메모를 읽는다."""
    return "창고를 정리했다.\n" * 2000 + "끝."


class Trip(BaseModel):
    """여행"""

    model_config = ConfigDict(extra="forbid")

    city: str
    count: int


@dataclass
class Rig:
    provider: str
    models: ModelRegistry
    folder: Path
    processes: list[subprocess.Popen[bytes]] = field(default_factory=list)

    @property
    def model(self) -> BaseChatModel:
        return self.models.get(f"{self.provider}:{MODELS[self.provider]}", "low")

    def log(self, kind: str) -> list[Any]:
        """가짜 CLI가 남긴 기록 가운데 한 가지. 프로세스마다 파일이 하나라서, 프로세스끼리의 차례는 뒤섞일 수 있다."""
        entries = [json.loads(line) for file in (self.folder / "log").iterdir() for line in file.read_text("utf-8").splitlines()]
        return [entry[kind] for entry in entries if kind in entry]


def script(folder: Path, name: str) -> str:
    """`fake_<이름>.py`를 돌리는 실행 파일. npm이 만드는 `codex.cmd`처럼 Windows에서는 배치 파일이다."""
    path, fake = folder / (f"{name}.cmd" if procs.WINDOWS else name), HERE / f"fake_{name}.py"
    path.write_text(
        f'@"{sys.executable}" "{fake}" %*\n' if procs.WINDOWS else f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n', "utf-8"
    )
    path.chmod(0o755)
    return str(path)


@pytest.fixture(params=MODELS)
async def rig(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Rig]:
    claude = script(tmp_path, "claude")
    settings = Settings(
        data_dir=tmp_path / "data",
        claude_path=claude,
        codex_path=script(tmp_path, "codex"),
        antigravity_path=script(tmp_path, "agy"),
        cli_max_sessions=2,
        strata_base_url="http://127.0.0.1:9",
        ollama_base_url="http://127.0.0.1:9",
    )
    rig = Rig(request.param, ModelRegistry(settings), tmp_path)
    real = procs.popen

    def popen(argv: Sequence[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        if argv[0] == claude:  # 따옴표가 든 인자는 배치 파일을 지나며 깨진다. 진짜 claude는 exe라 그런 일이 없다
            argv = [sys.executable, str(HERE / "fake_claude.py"), *argv[1:]]
        rig.processes.append(real(argv, **kwargs))
        return rig.processes[-1]

    monkeypatch.setattr(procs, "popen", popen)
    (tmp_path / "log").mkdir()
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log"))
    yield rig
    await rig.models.close()


async def test_streams_text_and_counts_tokens(rig: Rig) -> None:
    chunks = [c async for c in rig.model.astream([SystemMessage("짧게 답하라"), HumanMessage("안녕")])]
    assert len([c for c in chunks if c.text]) >= 2, "쓰는 대로 나눠서 온다"
    whole = reduce(join, chunks)
    assert isinstance(whole, AIMessageChunk) and whole.text == "1번째: 안녕"
    usage = whole.usage_metadata
    assert usage and (usage["input_tokens"], usage["output_tokens"]) == (100, 5)
    assert usage["input_token_details"]["cache_read"] == 90
    assert rig.log("opened") == [{"model": MODELS[rig.provider], "effort": "low", "system": "짧게 답하라"}]


async def test_same_conversation_stays_in_one_session(rig: Rig) -> None:
    talk: list[BaseMessage] = [HumanMessage("하나")]
    talk += [await rig.model.ainvoke(talk), HumanMessage("둘")]
    second = await rig.model.ainvoke(talk)
    assert second.text == "2번째: 둘" and len(rig.log("opened")) == 1, "새로 들어온 말만 이어서 준다"

    # 기억하는 세션이 없는 대화는 기록을 옮겨 새로 시작한다
    other = await rig.model.ainvoke([HumanMessage("처음 듣는 이야기"), AIMessage("그렇군요"), HumanMessage("이어서")])
    assert len(rig.log("opened")) == 2 and other.text.startswith("1번째") and "처음 듣는 이야기" in other.text and "이어서" in other.text


async def test_tools_run_here_not_in_the_cli(rig: Rig) -> None:
    bound = rig.model.bind_tools([add])
    talk: list[BaseMessage] = [HumanMessage("더해 줘")]
    asked = []
    while (answer := await bound.ainvoke(talk)).tool_calls:
        talk.append(answer)
        asked.append([call["args"] for call in answer.tool_calls])
        for call in answer.tool_calls:
            refused = call["args"]["b"] == 4
            text = "허락하지 않았다" if refused else str(add.invoke(call["args"]))
            talk.append(ToolMessage(text, tool_call_id=call["id"], status="error" if refused else "success"))
    first, second = {"a": 1, "b": 2}, {"a": 30, "b": 4}
    assert asked == ([[first], [second]] if rig.provider == "antigravity" else [[first, second]])
    assert answer.text == "답: 3, 실패 허락하지 않았다" and len(rig.log("opened")) == 1


async def test_structured_output_drops_the_chatter(rig: Rig) -> None:
    assert await rig.model.with_structured_output(Trip).ainvoke("어디로 갈까") == Trip(city="서울", count=3)


async def test_an_agent_uses_tools_and_then_answers_in_shape(rig: Rig) -> None:
    agent = create_agent(rig.model, [add], response_format=ProviderStrategy(Trip))
    state = await agent.ainvoke({"messages": [HumanMessage("더해서 알려 줘")]})
    assert state["structured_response"] == Trip(city="서울", count=3)
    assert [m.text for m in state["messages"] if isinstance(m, ToolMessage)] == ["3", "34"]


async def test_web_search_is_reported_once(rig: Rig) -> None:
    answer = await rig.model.bind_tools([{"type": "web_search"}]).ainvoke("찾아 줘")
    assert [(e["name"], e["args"], e["ok"]) for e in server_tools(answer)] == [("web_search", {"query": "langgraph"}, True)]
    assert answer.text == "1번째: 찾아 줘" and not answer.tool_calls


async def test_a_retry_inside_the_cli_is_shown(rig: Rig) -> None:
    answer = await rig.model.ainvoke("끊김")
    assert answer.text == "1번째: 끊김" and answer.additional_kwargs["retries"] == 1


@pytest.mark.parametrize(("words", "error"), [("한도", CliLimitReached), ("로그아웃", CliLoginRequired), ("갑자기", CliExited)])
async def test_failures_say_whether_to_try_again(rig: Rig, words: str, error: type[Exception]) -> None:
    with pytest.raises(error) as caught:
        await rig.model.ainvoke(words)
    assert outage(caught.value)
    assert getattr(caught.value, "is_retryable", None) is (error is CliExited)
    assert (await rig.model.ainvoke("안녕")).text == "1번째: 안녕", "한 번 실패해도 다음 호출은 새로 시작한다"


async def test_nothing_is_left_behind(rig: Rig) -> None:
    for words in ("하나", "둘", "셋"):
        await rig.model.ainvoke(words)
    assert len(rig.log("closed")) == 1, "자리가 모자라면 오래 쉰 대화부터 닫는다"
    assert len(rig.processes) == (1 if rig.provider == "codex" else 3), "Codex는 프로세스 하나가 대화를 모두 맡는다"
    await rig.models.close()
    assert len(rig.log("closed")) == 3 and all(p.poll() is not None for p in rig.processes)


async def test_shows_what_can_be_used(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    async def look() -> dict[str, Any]:
        return next(p for p in await rig.models.catalog(fresh=True) if p["id"] == rig.provider)

    found, spec = await look(), f"{rig.provider}:{MODELS[rig.provider]}"
    names = [model["id"] for model in found["models"]]
    assert found["ready"] and spec in names and "로그인됨" in found["detail"]
    assert len(set(names)) == len(names) and f"{rig.provider}:inner-model" not in names

    # 가벼운 일은 같은 회사의 가벼운 모델이 한다. 작업의 내용이 다른 회사로 넘어가면 안 된다
    assert rig.models.light(f"{rig.provider}:big", "demo:team") == spec
    assert rig.models.light(f"{rig.provider}:big", f"{rig.provider}:chosen") == f"{rig.provider}:chosen"
    assert rig.models.light("ollama:qwen3", spec) == "ollama:qwen3"

    monkeypatch.setenv("FAKE_LOGGED_OUT", "1")
    assert (await look())["detail"] == "로그인 필요"


async def test_thinks_as_deep_as_the_model_can(rig: Rig) -> None:
    providers = await rig.models.catalog()
    models = {m["name"]: (m["efforts"], m["effort"]) for p in providers if p["id"] == rig.provider for m in p["models"]}
    name, levels, default, wanted, sent = {
        "claude-code": ("claude-opus-5-6", ["low", "medium", "high", "xhigh", "max"], "medium", "minimal", "low"),
        "codex": ("gpt-6.2-sol", ["low", "medium", "high", "xhigh"], "low", "max", "xhigh"),
        "antigravity": ("gemini-helium", ["low", "high"], "high", "medium", "high"),
    }[rig.provider]
    assert models[name] == (levels, default)
    spec = f"{rig.provider}:{name}"
    for effort in ("", wanted):
        await rig.models.get(spec, effort).ainvoke(effort or "안녕")
    assert sorted(o["effort"] for o in rig.log("opened")) == sorted([default, sent])


# Codex ---------------------------------------------------------------


@codex
async def test_codex_runs_without_its_own_tools(rig: Rig) -> None:
    await rig.model.ainvoke("안녕")
    (thread,) = rig.log("thread")
    config = thread["config"]
    assert config["features.shell_tool"] is False and config["mcp_servers.notes.enabled"] is False and config["web_search"] == "disabled"
    assert "features.unified_exec" not in config, "이 버전이 모르는 기능은 말하지 않는다"
    assert thread["ephemeral"] and thread["sandbox"] == "read-only" and not thread["dynamicTools"]
    models = json.loads((rig.folder / "data" / "codex" / "models.json").read_text("utf-8"))["models"]
    assert {m["tool_mode"] for m in models} == {"direct"}


@codex
async def test_codex_is_refused_what_we_do_not_handle(rig: Rig) -> None:
    assert (await rig.model.ainvoke("명령")).text == "답: 거절됨 -32601"


# Antigravity -----------------------------------------------------------


@antigravity
async def test_antigravity_gets_long_results_in_pages(rig: Rig) -> None:
    bound = rig.model.bind_tools([read_note])
    talk: list[BaseMessage] = [HumanMessage("긴 글을 읽어 줘")]
    asked = await bound.ainvoke(talk)
    (call,) = asked.tool_calls
    answer = await bound.ainvoke([*talk, asked, ToolMessage(read_note.invoke({}), tool_call_id=call["id"])])
    assert answer.text == read_note.invoke({}) and not answer.tool_calls, "나머지 쪽을 읽는 것은 여기까지 오지 않는다"


@antigravity
async def test_antigravity_forgets_its_conversations(rig: Rig) -> None:
    left = rig.folder / "data" / "antigravity" / "left"  # 서버가 갑자기 꺼져 남은 것
    left.mkdir(parents=True)
    (left / "conversation").write_text("conversation-old", "utf-8")
    await rig.model.ainvoke("안녕")
    assert rig.log("cleaned") == [["conversation-old"]] and not left.exists()
    await rig.models.close()
    assert len(rig.log("cleaned")) == 2 and not list(left.parent.iterdir())


@antigravity
async def test_antigravity_is_told_about_missing_pictures(rig: Rig) -> None:
    picture = {"type": "image", "base64": "aGk=", "mime_type": "image/png"}
    answer = await rig.model.ainvoke([HumanMessage([{"type": "text", "text": "무엇일까"}, picture])])
    assert answer.text.startswith("1번째: 무엇일까") and "그림을 전할 수 없어" in answer.text
