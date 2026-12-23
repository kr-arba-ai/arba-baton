"""`claude -p` 흉내. 실제 CLI와 같은 줄 단위 JSON을 주고받고, 도구는 진짜로 MCP 서버에 붙어서 부른다.

마지막 사용자 말에 든 낱말로 무엇을 할지 정한다.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

args = dict(zip(sys.argv[1:], sys.argv[2:], strict=False))


def out(**message: Any) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def event(kind: str, **data: Any) -> None:
    out(type="stream_event", event={"type": kind, **data})


def begin() -> None:
    event("message_start", message={"model": args["--model"]})


def block(index: int, start: dict[str, Any], pieces: list[dict[str, Any]]) -> None:
    event("content_block_start", index=index, content_block=start)
    for piece in pieces:
        event("content_block_delta", index=index, delta=piece)
    event("content_block_stop", index=index)


def end(reason: str) -> None:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 5}
    event("message_delta", delta={"stop_reason": reason}, usage=usage)
    event("message_stop")


def say(text: str) -> None:
    begin()
    half = len(text) // 2
    block(0, {"type": "text", "text": ""}, [{"type": "text_delta", "text": t} for t in (text[:half], text[half:])])
    end("end_turn")
    out(type="result", subtype="success", stop_reason="end_turn", result=text)


def call_tool(call_id: str, name: str, arguments: dict[str, Any]) -> str:
    server = json.loads(args["--mcp-config"])["mcpServers"]["baton"]
    params = {"name": name, "arguments": arguments, "_meta": {"claudecode/toolUseId": call_id}}
    headers = {**server["headers"], "accept": "application/json, text/event-stream"}
    reply = httpx.post(
        server["url"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}, headers=headers, timeout=60
    )
    body = next((line[6:] for line in reply.text.splitlines() if line.startswith("data: {")), reply.text)
    result = json.loads(body)["result"]
    return ("실패 " if result.get("isError") else "") + result["content"][0]["text"]


def use_tools() -> None:
    calls = [("toolu_1", {"a": 1, "b": 2}), ("toolu_2", {"a": 30, "b": 4})]
    begin()
    for i, (call_id, arguments) in enumerate(calls):
        text = json.dumps(arguments)
        pieces = [{"type": "input_json_delta", "partial_json": p} for p in (text[:5], text[5:])]
        block(i, {"type": "tool_use", "id": call_id, "name": "mcp__baton__add", "input": {}}, pieces)
    end("tool_use")
    with ThreadPoolExecutor() as pool:
        say("답: " + ", ".join(pool.map(lambda c: call_tool(c[0], "add", c[1]), calls)))


def structured() -> None:
    begin()
    block(0, {"type": "text", "text": ""}, [{"type": "text_delta", "text": "먼저 덧붙이는 말"}])
    value = {"city": "서울", "count": 3}
    text = json.dumps(value, ensure_ascii=False)
    pieces = [{"type": "input_json_delta", "partial_json": p} for p in (text[:8], text[8:])]
    block(1, {"type": "tool_use", "id": "toolu_9", "name": "StructuredOutput", "input": {}}, pieces)
    end("tool_use")
    out(type="result", subtype="success", stop_reason="end_turn", structured_output=value)


for turns, line in enumerate(sys.stdin, 1):
    content = json.loads(line)["message"]["content"]
    heard = "\n".join(part.get("text", "") for part in content)
    if "더해" in heard:
        use_tools()
    elif "--json-schema" in args:
        structured()
    elif "한도" in heard:
        out(type="rate_limit_event", rate_limit_info={"unifiedWindows": {"five_hour": {"status": "rejected"}}})
        out(type="result", subtype="error_during_execution", is_error=True, result="잠시 뒤에 다시")
    elif "로그아웃" in heard:
        sys.stderr.write("Not logged in · Please run /login\n")
        sys.exit(1)
    elif "갑자기" in heard:
        begin()
        sys.exit(0)
    else:
        say(f"{turns}번째: {heard}")
