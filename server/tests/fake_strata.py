"""Strata 앱 흉내. 진짜가 보내는 사건의 차례와 모양을 그대로 옮겼다."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

MODEL, KEY, SEAL = "qwen4-35b-a3b-ud-q4_k_xl", "made-up", "strata.r1:"


class FakeStrata:
    def __init__(self) -> None:
        self.key, self.loaded = KEY, True
        self.answers: list[dict[str, Any]] = []  # 차례로 할 답: `think`, 그리고 `text`·`call`·`error` 가운데 하나
        self.asked: list[dict[str, Any]] = []  # 받은 요청
        self.app = Starlette()
        self.app.add_route("/v1/models", self.models)
        self.app.add_route("/v1/responses", self.responses, ["POST"])

    async def models(self, request: Request) -> Response:
        model = {"id": MODEL, "object": "model", "owned_by": "strata", "status": {"value": "loaded"}, "context_length": 131072}
        model |= {"architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}}
        painter = {"id": "painter", "owned_by": "strata", "architecture": {"input_modalities": ["text"], "output_modalities": ["image"]}}
        data = [model, model | {"id": "qwen4", "alias_of": MODEL}, painter] if self.loaded else []
        return self._refuse(request) or JSONResponse({"object": "list", "data": data})

    async def responses(self, request: Request) -> Response:
        if refused := self._refuse(request):
            return refused
        if not self.loaded:
            return JSONResponse({"error": "Load a native Strata model to use the Responses API."}, 503)
        self.asked.append(await request.json())
        lines = (f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n" for kind, data in self._events(self.answers.pop(0)))
        return StreamingResponse(lines, media_type="text/event-stream")

    def _refuse(self, request: Request) -> Response | None:
        if not self.key or request.headers.get("authorization") == f"Bearer {self.key}":
            return None
        return JSONResponse({"error": "Invalid API key"}, 401)

    def _events(self, answer: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
        response = {"id": "resp_1", "object": "response", "created_at": 1, "status": "in_progress", "model": MODEL, "output": []}
        response |= {"parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "error": None, "usage": None}
        yield "response.created", {"response": response}
        yield "response.in_progress", {"response": response}

        thought, blank = answer["think"], [{"type": "reasoning_text", "text": ""}]
        thinking = {"id": "rs_1", "type": "reasoning", "summary": []}
        yield "response.output_item.added", {"output_index": 0, "item": thinking | {"status": "in_progress", "content": blank}}
        for word in thought.split():
            yield "response.reasoning_text.delta", {"output_index": 0, "content_index": 0, "item_id": "rs_1", "delta": word}
        sealed = SEAL + base64.b64encode(json.dumps({"text": thought}).encode()).decode()
        thinking |= {"status": "completed", "content": [{"type": "reasoning_text", "text": thought}], "encrypted_content": sealed}
        yield "response.output_item.done", {"output_index": 0, "item": thinking}
        output = [thinking]

        if text := answer.get("text"):
            item = {"id": "msg_1", "type": "message", "role": "assistant"}
            yield "response.output_item.added", {"output_index": 1, "item": item | {"status": "in_progress", "content": []}}
            part = {"type": "output_text", "text": "", "annotations": [], "logprobs": []}
            yield "response.content_part.added", {"output_index": 1, "content_index": 0, "item_id": "msg_1", "part": part}
            for letter in text:
                yield "response.output_text.delta", {"output_index": 1, "content_index": 0, "item_id": "msg_1", "delta": letter}
            output.append(item | {"status": "completed", "content": [part | {"text": text}]})
        elif call := answer.get("call"):
            item = {"id": "fc_1", "type": "function_call", "call_id": f"call_{len(self.asked)}", "name": call[0]}
            yield "response.output_item.added", {"output_index": 1, "item": item | {"status": "in_progress", "arguments": ""}}
            yield "response.function_call_arguments.delta", {"output_index": 1, "item_id": "fc_1", "delta": json.dumps(call[1])}
            output.append(item | {"status": "completed", "arguments": json.dumps(call[1])})
        else:
            yield "response.failed", {"response": response | {"status": "failed", "error": answer["error"], "output": output}}
            return
        yield "response.output_item.done", {"output_index": 1, "item": output[1]}
        usage = {"input_tokens": 100, "input_tokens_details": {"cached_tokens": 90}, "output_tokens": 20, "total_tokens": 120}
        usage |= {"output_tokens_details": {"reasoning_tokens": 15}}
        yield "response.completed", {"response": response | {"status": "completed", "output": output, "usage": usage}}


def thoughts(request: dict[str, Any]) -> list[str]:
    """요청에 실려 온 앞의 생각. 서버는 `content`가 있으면 그것을, 없으면 봉해 둔 것을 읽는다."""
    found = []
    for item in request["input"]:
        if item.get("type") == "reasoning":
            sealed = item.get("encrypted_content", "").removeprefix(SEAL)
            content = item.get("content")
            found.append(content[0]["text"] if content else json.loads(base64.b64decode(sealed))["text"])
    return found
