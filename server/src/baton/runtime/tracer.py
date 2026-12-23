"""추적: 모델 호출마다 토큰, 비용, 걸린 시간, 주고받은 내용을 남긴다.

LangChain 콜백이라 그래프의 어디서 부르든(에이전트, 결과 확인, 요약) 빠지지 않는다.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import LLMResult

from baton.context import Meter
from baton.db.pool import Db, js
from baton.graph.middleware.timeline import shorten
from baton.llm.pricing import Tokens, cost
from baton.llm.registry import EFFORT, SPEC
from baton.runtime.recorder import Recorder


@dataclass
class _Open:
    metadata: Mapping[str, Any]
    request: list[dict[str, Any]]
    started: float = field(default_factory=time.monotonic)
    first_token: float | None = None


class Tracer(AsyncCallbackHandler):
    def __init__(self, db: Db, recorder: Recorder, meter: Meter, prices: Mapping[str, Any]):
        self._db, self._recorder, self._meter, self._prices = db, recorder, meter, prices
        self._open: dict[uuid.UUID, _Open] = {}

    async def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[BaseMessage]],
        *,
        run_id: uuid.UUID,
        metadata: dict[str, Any] | None = None,
        **_: Any,
    ) -> None:
        self._open[run_id] = _Open(metadata or {}, _new_messages(messages[0]))

    async def on_llm_new_token(self, token: Any, *, chunk: Any = None, run_id: uuid.UUID, **_: Any) -> None:
        call = self._open.get(run_id)
        message = getattr(chunk, "message", None)
        if message is not None and not (message.content or message.tool_call_chunks or message.additional_kwargs.keys() - {"retries"}):
            return  # 연결됐거나 다시 부른다는 소식일 뿐 답이 온 것은 아니다
        if call and call.first_token is None:
            call.first_token = time.monotonic()

    async def on_llm_end(self, response: LLMResult, *, run_id: uuid.UUID, **_: Any) -> None:
        generation = response.generations[0][0]
        message = getattr(generation, "message", None)
        await self._save(run_id, "ok", message=message if isinstance(message, AIMessage) else None)

    async def on_llm_error(self, error: BaseException, *, run_id: uuid.UUID, **_: Any) -> None:
        await self._save(run_id, "cancelled" if isinstance(error, asyncio.CancelledError) else "error", error=str(error) or repr(error))

    async def _save(self, run_id: uuid.UUID, status: str, *, message: AIMessage | None = None, error: str = "") -> None:
        call = self._open.pop(run_id, None)
        if call is None:
            return
        now, about = time.monotonic(), call.metadata
        spec = about.get(SPEC) or f"{about.get('ls_provider', '')}:{about.get('ls_model_name', '')}"
        tokens = Tokens.of(message.usage_metadata if message else None)
        price = cost(spec, tokens, self._prices)
        self._meter.cost += price or 0.0
        await self._db.run(
            "insert into model_calls (id, run_id, step_id, node, role, model, effort, status, error, input_tokens, cached_tokens,"
            " output_tokens, thinking_tokens, cost_usd, first_token_ms, duration_ms, request, response)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                run_id.hex,
                self._recorder.run_id,
                about.get("step_id"),
                about.get("lc_source") or about.get("node") or "",
                about.get("role") or "",
                spec,
                about.get(EFFORT) or "",
                status,
                error[:4000],
                tokens.input,
                tokens.cached,
                tokens.output,
                tokens.thinking or (message.additional_kwargs.get("thinking_tokens", 0) if message else 0),
                price,
                round((call.first_token - call.started) * 1000) if call.first_token else None,
                round((now - call.started) * 1000),
                js(call.request),
                js(_brief(message) if message else {}),
            ),
        )
        total = await self._db.row(
            "update runs set model_calls = model_calls + 1, input_tokens = input_tokens + %s, cached_tokens = cached_tokens + %s,"
            " output_tokens = output_tokens + %s, cost_usd = cost_usd + %s, updated_at = now() where id = %s"
            " returning model_calls, input_tokens, cached_tokens, output_tokens, cost_usd::float8 as cost_usd",
            (tokens.input, tokens.cached, tokens.output, price or 0, self._recorder.run_id),
        )
        if total:
            self._recorder.show("usage", **total)


def _new_messages(messages: Sequence[BaseMessage]) -> list[dict[str, Any]]:
    """지난 호출 뒤에 새로 붙은 것만. 대화는 매번 처음부터 다시 보내므로 다 남기면 같은 글이 수십 번 쌓인다."""
    start = max((i for i, m in enumerate(messages) if isinstance(m, AIMessage)), default=-1) + 1
    return [_brief(m) for m in messages[start:]]


def _brief(message: BaseMessage) -> dict[str, Any]:
    brief: dict[str, Any] = {"type": message.type, "text": shorten(message.text, 12_000)}
    if isinstance(message, AIMessage):
        brief["tools"] = [{"name": c["name"], "args": shorten(c["args"], 2000)} for c in message.tool_calls]
        brief["info"] = {k: v for k, v in message.response_metadata.items() if k in ("stop_reason", "finish_reason", "session")}
    elif name := message.name:
        brief["name"] = name
    return brief
