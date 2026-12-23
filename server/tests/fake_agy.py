"""`agy` 흉내. 폴더에 적힌 에이전트 파일을 읽고, 도구는 진짜처럼 하나씩 부르며, 긴 결과는 잘라 버린다."""

from __future__ import annotations

import itertools
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fake_cli import CALLS, TRIP, call_tool, halves, log, out

if sys.argv[1:] == ["models"]:
    if os.environ.get("FAKE_LOGGED_OUT"):
        sys.exit("Please sign in to view available models. Launch the CLI without arguments to sign in.")
    for slug in ("gemini-helium-high", "gemini-helium-low", "gemini-4-hydrogen-low"):
        print(f"{slug}\t{slug.title()}")
    sys.exit()
if sys.argv[1:4] == ["conversations", "clean", "--yes"]:
    log(cleaned=sys.argv[4:])
    sys.exit()

LIMIT = 10_240  # 이보다 긴 도구 결과(바이트)는 앞뒤만 남는다

args = dict(zip(sys.argv[1:], sys.argv[2:], strict=False))
_, head, system = Path(".agents/agents/baton.md").read_text("utf-8").split("---\n", 2)
agent = {name: value for name, _, value in (line.partition(": ") for line in head.splitlines())}
servers = json.loads(agent["mcpServers"])
conversation = f"conversation-{os.getpid()}"
numbers = itertools.count()


def step(kind: str, state: str = "DONE", *, at: int | None = None, **more: Any) -> int:
    index = next(numbers) if at is None else at
    out(event="step_update", step_update={"conversation_id": conversation, "step_index": index, "state": state, "step_type": kind, **more})
    return index


def result(status: str = "SUCCESS", **more: Any) -> None:
    out(event="result", result={"conversation_id": conversation, "status": status, **more})


def usage() -> dict[str, int]:
    return {"input_tokens": 10, "cache_read_tokens": 90, "output_tokens": 5, "thinking_tokens": 0}


def use(name: str, arguments: dict[str, Any]) -> str:
    with ThreadPoolExecutor() as pool:
        waiting = pool.submit(call_tool, servers[0]["serverUrl"], servers[0]["headers"], name, arguments)
        step("agent_response", usage=usage())
        index = step("tool", "ACTIVE", tool_name=f"mcp_baton_{name}")
        text = waiting.result()
    if len(text.encode()) > LIMIT:
        text = "The tool's output was truncated due to being too long."
    step("tool", at=index, tool_name=f"mcp_baton_{name}", tool_info={"output": text})
    return text


def read_all(first: str) -> str:
    """나눠 준 결과를 끝까지 읽어 하나로 잇는다."""
    text, _, note = first.rpartition("\n\n[")
    asked = re.search(r'read_rest\(result="(\w+)", page=2…(\d+)\)', note)
    assert asked, first
    rest = [use("read_rest", {"result": asked[1], "page": page}) for page in range(2, int(asked[2]) + 1)]
    return text + "".join(page.split("\n", 1)[1] for page in rest)


def answer(text: str) -> None:
    if "--json-schema" in args:
        step("agent_response", text_delta="먼저 덧붙이는 말", usage=usage())
        result(response="", structured_output=TRIP)
        return
    index = next(numbers)
    first, rest = halves(text)
    step("agent_response", "ACTIVE", at=index, text_delta=first)
    step("agent_response", at=index, text_delta=rest, usage=usage())
    result(response=text)


log(opened={"model": args["--model"], "effort": args.get("--effort"), "system": system.strip()}, tools=json.loads(agent["tools"]))
out(event="init", conversation_id=conversation, init={"model": args["--model"], "tools": []})
for turns, line in enumerate(sys.stdin, 1):
    heard = json.loads(line)["message"]["content"]
    reply = f"{turns}번째: {heard}"
    step("user_input")
    if "한도" in heard:
        result("ERROR", error="RESOURCE_EXHAUSTED: You have exhausted your quota.")
        continue
    if "로그아웃" in heard:
        sys.exit("Error: authentication required. Run 'agy login' to log in, then retry.")
    if "갑자기" in heard:
        sys.exit()
    if "더해" in heard:
        reply = "답: " + ", ".join([use("add", arguments) for arguments in CALLS])
    if "긴 글" in heard:
        reply = read_all(use("read_note", {}))
    if "찾아" in heard:
        about = {"parameters": {"query": "langgraph"}}
        index = step("tool", "ACTIVE", tool_name="search_web", tool_info=about)
        step("tool", at=index, tool_name="search_web", tool_info=about)
    if "끊김" in heard:
        step("error_message")
    answer(reply)
log(closed=1)
