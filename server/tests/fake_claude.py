"""`claude` 흉내. 실제 CLI와 같은 줄 단위 JSON을 주고받는다. 마지막 사용자 말에 든 낱말로 무엇을 할지 정한다."""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fake_cli import CALLS, TRIP, call_tool, halves, log, out

if sys.argv[1:3] == ["auth", "status"]:
    out(loggedIn=not os.environ.get("FAKE_LOGGED_OUT"), planTier="max")
    sys.exit()

args = dict(zip(sys.argv[1:], sys.argv[2:], strict=False))


def event(kind: str, **data: Any) -> None:
    out(type="stream_event", event={"type": kind, **data})


def begin() -> None:
    event("message_start", message={"model": args["--model"]})


def block(index: int, start: dict[str, Any], pieces: list[dict[str, Any]]) -> None:
    event("content_block_start", index=index, content_block=start)
    for piece in pieces:
        event("content_block_delta", index=index, delta=piece)
    event("content_block_stop", index=index)


def write(index: int, text: str) -> None:
    block(index, {"type": "text", "text": ""}, [{"type": "text_delta", "text": t} for t in halves(text)])


def use(index: int, call_id: str, name: str, arguments: dict[str, Any]) -> None:
    pieces = [{"type": "input_json_delta", "partial_json": p} for p in halves(json.dumps(arguments, ensure_ascii=False))]
    block(index, {"type": "tool_use", "id": call_id, "name": name, "input": {}}, pieces)


def end(reason: str) -> None:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 5}
    event("message_delta", delta={"stop_reason": reason}, usage=usage)
    event("message_stop")


def add_numbers() -> str:
    server = json.loads(args["--mcp-config"])["mcpServers"]["baton"]
    begin()
    for i, arguments in enumerate(CALLS):
        use(i, f"toolu_{i}", "mcp__baton__add", arguments)
    end("tool_use")
    with ThreadPoolExecutor() as pool:
        waiting = [
            pool.submit(call_tool, server["url"], server["headers"], "add", arguments, **{"claudecode/toolUseId": f"toolu_{i}"})
            for i, arguments in enumerate(CALLS)
        ]
        return "답: " + ", ".join(w.result() for w in waiting)


def search() -> None:
    begin()
    use(0, "srv_1", "WebSearch", {"query": "langgraph"})
    end("tool_use")
    found = {"type": "tool_result", "tool_use_id": "srv_1", "content": "pypi.org"}
    out(type="user", message={"role": "user", "content": [found]})


def answer(text: str) -> None:
    begin()
    if "--json-schema" in args:
        write(0, "먼저 덧붙이는 말")
        use(1, "toolu_9", "StructuredOutput", TRIP)
        end("tool_use")
        out(type="result", subtype="success", stop_reason="end_turn", structured_output=TRIP)
    else:
        write(0, text)
        end("end_turn")
        out(type="result", subtype="success", stop_reason="end_turn", result=text)


log(opened={"model": args["--model"], "effort": args.get("--effort"), "system": args["--system-prompt"]})
for turns, line in enumerate(sys.stdin, 1):
    heard = "\n".join(part.get("text", "") for part in json.loads(line)["message"]["content"])
    reply = f"{turns}번째: {heard}"
    if "한도" in heard:
        out(type="rate_limit_event", rate_limit_info={"unifiedWindows": {"five_hour": {"status": "rejected"}}})
        out(type="result", subtype="error_during_execution", is_error=True, result="잠시 뒤에 다시")
        continue
    if "로그아웃" in heard:
        sys.stderr.write("Not logged in · Please run /login\n")
        sys.exit(1)
    if "갑자기" in heard:
        begin()
        sys.exit()
    if "더해" in heard:
        reply = add_numbers()
    if "찾아" in heard:
        search()
    if "끊김" in heard:
        out(type="system", subtype="api_retry", attempt=1, error="overloaded")
    answer(reply)
log(closed=1)
