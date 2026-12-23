"""`ChatClaudeCode`: 진짜 CLI 대신 같은 규약으로 말하는 `fake_claude.py`를 띄워서 본다."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel

from baton import procs
from baton.llm.claude_code import ChatClaudeCode, ClaudeCodeLimitReached, ClaudeCodeLoginRequired, session
from baton.llm.claude_code.errors import ClaudeCodeExited
from baton.llm.claude_code.pool import ClaudeCodeRuntime
from baton.llm.errors import outage

FAKE = Path(__file__).with_name("fake_claude.py")


@tool
def add(a: int, b: int) -> int:
    """더한다."""
    return a + b


class Trip(BaseModel):
    """여행"""

    city: str
    count: int


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """켠 프로세스들의 인자."""
    real, seen = procs.popen, list[list[str]]()

    def popen(argv: Sequence[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        seen.append(list(argv))
        return real([sys.executable, str(FAKE), *argv[1:]], **kwargs)

    monkeypatch.setenv("PYTHONUTF8", "1")
    monkeypatch.setattr(procs, "popen", popen)
    monkeypatch.setattr(session, "find_cli", lambda path: path)
    return seen


@pytest.fixture
async def model(started: list[list[str]], tmp_path: Path) -> AsyncIterator[ChatClaudeCode]:
    runtime = ClaudeCodeRuntime(max_processes=2)
    yield ChatClaudeCode(model="claude-opus-5-6", reasoning_effort="low", cwd=tmp_path, runtime=runtime)
    await runtime.close()


async def test_streams_text_and_counts_tokens(model: ChatClaudeCode, started: list[list[str]]) -> None:
    chunks = [c async for c in model.astream([SystemMessage("짧게 답하라"), HumanMessage("안녕")])]
    assert len([c for c in chunks if c.text]) >= 2, "쓰는 대로 나눠서 온다"
    whole = chunks[0]
    for chunk in chunks[1:]:
        whole += chunk
    assert isinstance(whole, AIMessageChunk) and whole.text == "1번째: 안녕"
    usage = whole.usage_metadata
    assert usage and usage["input_tokens"] == 100 and usage["output_tokens"] == 5
    assert usage["input_token_details"]["cache_read"] == 90
    argv = started[0]
    assert argv[argv.index("--system-prompt") + 1] == "짧게 답하라" and argv[argv.index("--effort") + 1] == "low"


async def test_same_conversation_stays_in_one_process(model: ChatClaudeCode, started: list[list[str]]) -> None:
    talk: list[BaseMessage] = [HumanMessage("하나")]
    talk += [await model.ainvoke(talk), HumanMessage("둘")]
    second = await model.ainvoke(talk)
    assert second.text == "2번째: 둘" and len(started) == 1, "새로 들어온 말만 이어서 준다"

    # 기억하는 프로세스가 없는 대화는 기록을 옮겨 새로 시작한다
    other = await model.ainvoke([HumanMessage("처음 듣는 이야기"), AIMessage("그렇군요"), HumanMessage("이어서")])
    assert len(started) == 2 and other.text.startswith("1번째") and "처음 듣는 이야기" in other.text and "이어서" in other.text


async def test_tools_run_here_not_in_the_cli(model: ChatClaudeCode, started: list[list[str]]) -> None:
    bound = model.bind_tools([add])
    talk: list[BaseMessage] = [HumanMessage("더해 줘")]
    asked = await bound.ainvoke(talk)
    assert [(c["id"], c["name"], c["args"]) for c in asked.tool_calls] == [
        ("toolu_1", "add", {"a": 1, "b": 2}),
        ("toolu_2", "add", {"a": 30, "b": 4}),
    ]
    results = [ToolMessage(str(add.invoke(c["args"])), tool_call_id=c["id"]) for c in asked.tool_calls]
    results[1] = ToolMessage("허락하지 않았다", tool_call_id="toolu_2", status="error")
    answer = await bound.ainvoke([*talk, asked, *results])
    assert answer.text == "답: 3, 실패 허락하지 않았다" and not answer.tool_calls and len(started) == 1


async def test_structured_output_drops_the_chatter(model: ChatClaudeCode) -> None:
    assert await model.with_structured_output(Trip).ainvoke("어디로 갈까") == Trip(city="서울", count=3)


@pytest.mark.parametrize(
    ("words", "error"),
    [("한도", ClaudeCodeLimitReached), ("로그아웃", ClaudeCodeLoginRequired), ("갑자기", ClaudeCodeExited)],
)
async def test_failures_say_whether_to_try_again(model: ChatClaudeCode, words: str, error: type[Exception]) -> None:
    with pytest.raises(error) as caught:
        await model.ainvoke(words)
    assert outage(caught.value)
    assert getattr(caught.value, "is_retryable", None) is (error is ClaudeCodeExited)


async def test_no_process_is_left_behind(started: list[list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[subprocess.Popen[bytes]] = []
    wrapped = procs.popen
    monkeypatch.setattr(procs, "popen", lambda argv, **kwargs: opened.append(wrapped(argv, **kwargs)) or opened[-1])
    runtime = ClaudeCodeRuntime(max_processes=1)
    model = ChatClaudeCode(model="claude-opus-5-6", cwd=tmp_path, runtime=runtime)
    for words in ("하나", "둘"):
        await model.ainvoke(words)
    assert len(opened) == 2 and opened[0].poll() is not None, "자리가 모자라면 오래 쉰 것부터 닫는다"
    await runtime.close()
    assert all(p.poll() is not None for p in opened)
