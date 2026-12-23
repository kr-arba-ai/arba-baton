"""`codex` 흉내. `app-server`는 진짜처럼 한 프로세스에서 여러 대화를 들고 JSON-RPC로 말한다."""

from __future__ import annotations

import itertools
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any

from fake_cli import CALLS, TRIP, halves, log, out

if sys.argv[1:] == ["login", "status"]:
    gone = os.environ.get("FAKE_LOGGED_OUT")
    print("Not logged in" if gone else "Logged in using ChatGPT")
    sys.exit(1 if gone else 0)
if sys.argv[1:] == ["debug", "models"]:
    levels = [{"effort": effort, "description": ""} for effort in ("low", "medium", "high", "xhigh", "ultra")]
    luna = {"slug": "gpt-6-luna", "visibility": "list", "supported_reasoning_levels": levels, "default_reasoning_level": "medium"}
    sol, inner = luna | {"slug": "gpt-6.2-sol", "default_reasoning_level": "low"}, {"slug": "inner-model", "visibility": "hide"}
    out(models=[model | {"tool_mode": "code"} for model in (luna, sol, inner)])
    sys.exit()


@dataclass
class Thread:
    id: str
    params: dict[str, Any]
    turns: int = 0
    schema: Any = None
    calls: dict[int, str | None] = field(default_factory=dict)  # 도구를 부른 요청의 번호 → 받은 답


threads: dict[str, Thread] = {}
numbers = itertools.count(1)


def tell(thread: Thread, method: str, **params: Any) -> None:
    out(method=method, params={"threadId": thread.id, "turnId": f"turn-{thread.turns}", **params})


def ask(thread: Thread, method: str, **params: Any) -> None:
    number = next(numbers)
    thread.calls[number] = None
    out(id=number, method=method, params={"threadId": thread.id, "turnId": f"turn-{thread.turns}", **params})


def count(thread: Thread) -> None:
    used = {"inputTokens": 100, "cachedInputTokens": 90, "cacheWriteInputTokens": 0, "outputTokens": 5, "reasoningOutputTokens": 0}
    tell(thread, "rawResponse/completed", usage=used)


def write(thread: Thread, text: str, phase: str = "final_answer") -> None:
    item = {"type": "agentMessage", "id": f"msg-{next(numbers)}", "phase": phase}
    tell(thread, "item/started", item=item)
    for piece in halves(text):
        tell(thread, "item/agentMessage/delta", itemId=item["id"], delta=piece)
    tell(thread, "item/completed", item={**item, "text": text})


def answer(thread: Thread, text: str) -> None:
    if thread.schema:
        write(thread, "먼저 덧붙이는 말", "commentary")
        text = json.dumps(TRIP, ensure_ascii=False)
    write(thread, text)
    count(thread)
    tell(thread, "turn/completed", turn={"id": f"turn-{thread.turns}", "status": "completed", "error": None})


def fail(thread: Thread, kind: str, message: str) -> None:
    tell(thread, "turn/completed", turn={"status": "failed", "error": {"message": message, "codexErrorInfo": kind}})


def begin(thread: Thread, params: dict[str, Any]) -> None:
    thread.turns, thread.schema = thread.turns + 1, params.get("outputSchema")
    if thread.turns == 1:
        given = thread.params
        log(opened={"model": given["model"], "effort": params.get("effort"), "system": given["baseInstructions"]}, thread=given)
    heard = "\n".join(part.get("text", "") for part in params["input"])
    if "한도" in heard:
        return fail(thread, "usageLimitExceeded", "You've hit your usage limit.")
    if "로그아웃" in heard:
        return fail(thread, "unauthorized", "token expired")
    if "갑자기" in heard:
        sys.exit()
    if "더해" in heard:
        for i, arguments in enumerate(CALLS):
            ask(thread, "item/tool/call", callId=f"call_{i}", tool="add", arguments=arguments)
            if i == 0:  # 답을 마쳤다는 신호가 두 번째 호출보다 먼저 오기도 한다
                count(thread)
        return None
    if "명령" in heard:
        return ask(thread, "item/commandExecution/requestApproval", command="rm -rf /")
    if "찾아" in heard:
        tell(thread, "item/started", item={"type": "webSearch", "id": "ws_1", "query": ""})
        tell(thread, "item/completed", item={"type": "webSearch", "id": "ws_1", "query": "langgraph", "results": [{"domain": "pypi.org"}]})
    if "끊김" in heard:
        tell(thread, "error", error={"message": "stream disconnected"}, willRetry=True)
    return answer(thread, f"{thread.turns}번째: {heard}")


def hear(message: dict[str, Any]) -> None:
    """부른 도구의 답. 다 모이면 이어서 말한다."""
    thread = next((t for t in threads.values() if message["id"] in t.calls), None)
    if thread is None:
        return
    if error := message.get("error"):
        text = f"거절됨 {error['code']}"
    else:
        result = message["result"]
        text = ("" if result["success"] else "실패 ") + result["contentItems"][0]["text"]
    thread.calls[message["id"]] = text
    if None not in thread.calls.values():
        texts, thread.calls = [str(t) for t in thread.calls.values()], {}
        answer(thread, "답: " + ", ".join(texts))


for line in sys.stdin:
    message = json.loads(line)
    params, reply = message.get("params") or {}, dict[str, Any]()
    match message.get("method"):
        case None:
            hear(message)
            continue
        case "initialized":
            continue
        case "experimentalFeature/list":
            reply = {"data": [{"name": name} for name in ("shell_tool", "apps", "brand_new")]}
        case "config/read":
            reply = {"config": {"mcp_servers": {"notes": {"command": "notes"}}}}
        case "thread/start":
            thread = Thread(f"thread-{next(numbers)}", params)
            threads[thread.id] = thread
            reply = {"thread": {"id": thread.id}}
        case "turn/start":
            thread = threads[params["threadId"]]
            out(id=message["id"], result={"turn": {"id": f"turn-{thread.turns + 1}"}})
            begin(thread, params)
            continue
        case "thread/unsubscribe":
            log(closed=1)
            del threads[params["threadId"]]
    out(id=message["id"], result=reply)
