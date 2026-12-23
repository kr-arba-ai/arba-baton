"""화면의 진행 기록: 에이전트가 한 말과 쓴 도구를 사건으로 낸다."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

from langchain.agents.middleware import ModelRequest, ToolCallRequest
from langchain_core.messages import AIMessage, ToolMessage

from baton.context import RunContext, emit
from baton.graph.middleware.base import CallModel, CallTool, Layer, context_of

MAX_TEXT = 6000


class Timeline(Layer):
    async def awrap_model_call(self, request: ModelRequest[RunContext], handler: CallModel) -> Any:
        context = request.runtime.context
        with context.gate.busy():
            response = await handler(request)
        for message in response.result:
            if isinstance(message, AIMessage):
                for event in server_tools(message):
                    emit("tool.finished", context.step_id, **event)
                if message.tool_calls and message.text.strip():
                    emit("message", context.step_id, id=message.id, text=message.text)
        return response

    async def awrap_tool_call(self, request: ToolCallRequest, handler: CallTool) -> Any:
        context, call = context_of(request), request.tool_call
        if call["name"] == "ask_user":  # 사용자를 기다리는 일이라 '일하는 중'이 아니다. 질문은 승인함에 보인다
            return await handler(request)
        emit("tool.started", context.step_id, id=call["id"], name=call["name"], args=shorten(call["args"]))
        started = time.monotonic()
        with context.gate.busy():
            result = await handler(request)
        ok = not (isinstance(result, ToolMessage) and result.status == "error")
        output = result.text if isinstance(result, ToolMessage) else ""
        elapsed = round((time.monotonic() - started) * 1000)
        emit("tool.finished", context.step_id, id=call["id"], name=call["name"], ok=ok, output=shorten(output), ms=elapsed)
        return result


def shorten(value: Any, limit: int = MAX_TEXT) -> Any:
    """기록에는 앞부분만 남긴다. 전체는 작업 폴더의 파일이나 체크포인트에 있다."""
    if isinstance(value, str):
        return value if len(value) <= limit else f"{value[:limit]}\n… ({len(value):,}자 중 앞부분)"
    if isinstance(value, dict):
        return {k: shorten(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        return [shorten(v, limit) for v in value]
    return value


def server_tools(message: AIMessage) -> Iterator[dict[str, Any]]:
    """제공자가 스스로 실행한 도구(웹 검색 등). LangChain의 표준 블록과 CLI 연결의 기록을 같은 모양으로 바꾼다."""
    records = {used["id"]: used for used in message.additional_kwargs.get("server_tools", ())}  # 시작과 끝이 따로 온다. 끝의 것을 쓴다
    for used in records.values():
        yield _event(used["id"], used["name"], used["args"], not used["is_error"], used["output"])
    blocks = message.content_blocks if isinstance(message.content, list) else []
    results: dict[Any, Any] = {b["tool_call_id"]: b for b in blocks if b["type"] == "server_tool_result"}
    for block in blocks:
        if block["type"] == "server_tool_call":
            result = results.get(block["id"], {})
            yield _event(block["id"], block["name"], block.get("args"), result.get("status") != "error", result.get("output"))


def _event(call_id: str, name: str, args: Any, ok: bool, output: Any) -> dict[str, Any]:
    text = output if isinstance(output, str) else "" if output is None else str(output)
    return {"id": call_id, "name": name, "args": shorten(args or {}), "ok": ok, "output": shorten(text), "server": True}
