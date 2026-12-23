"""데모 모델: 키도 인터넷도 없이 전체 흐름을 보여 주는 가짜 모델.

답만 각본(script.py)에서 나올 뿐 계획, 승인, 도구 실행, 확인, 체크포인트, 기록은 모두 진짜로 돈다.
화면을 둘러보거나 자동 시험을 돌릴 때 쓴다.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.chat_models import agenerate_from_stream
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from baton.llm.demo.script import Turn, answer

PIECE = 8  # 한 번에 흘려보내는 글자 수


class DemoChatModel(BaseChatModel):
    model: str = "team"
    delay: float = 0.02

    @property
    def _llm_type(self) -> str:
        return "demo"

    def bind_tools(self, tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool], **kwargs: Any) -> Runnable[Any, AIMessage]:
        return self.bind(tools=[convert_to_openai_tool(t) for t in tools], **kwargs)

    def _generate(
        self, messages: list[BaseMessage], stop: list[str] | None = None, run_manager: CallbackManagerForLLMRun | None = None, **kwargs: Any
    ) -> ChatResult:
        raise NotImplementedError("비동기 호출만 지원합니다")

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return await agenerate_from_stream(self._astream(messages, stop, run_manager, **kwargs))

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        schema = (kwargs.get("response_format") or {}).get("json_schema", {}).get("name", "")
        turn = answer(messages, schema)
        made = 0
        for piece in _pieces(turn):
            made += len(piece.text) + sum(len(c["args"] or "") for c in piece.tool_call_chunks)
            await asyncio.sleep(self.delay)
            chunk = ChatGenerationChunk(message=piece)
            if run_manager:
                await run_manager.on_llm_new_token(piece.text, chunk=chunk)
            yield chunk
        given = sum(len(m.text) for m in messages)
        total = UsageMetadata(input_tokens=given // 2, output_tokens=made // 2, total_tokens=given // 2 + made // 2)
        yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=total, chunk_position="last"))


def _pieces(turn: Turn) -> list[AIMessageChunk]:
    text = json.dumps(turn.data, ensure_ascii=False) if turn.data is not None else turn.text
    out = [AIMessageChunk(content=text[i : i + PIECE]) for i in range(0, len(text), PIECE)]
    for index, (name, args) in enumerate(turn.tools):
        raw, call_id = json.dumps(args, ensure_ascii=False), f"demo_{uuid.uuid4().hex[:12]}"
        out.append(_call(index, call_id, name, ""))
        out += [_call(index, None, None, raw[i : i + PIECE * 8]) for i in range(0, len(raw), PIECE * 8)]
    return out


def _call(index: int, call_id: str | None, name: str | None, args: str) -> AIMessageChunk:
    return AIMessageChunk(
        content="", tool_call_chunks=[{"name": name, "args": args, "id": call_id, "index": index, "type": "tool_call_chunk"}]
    )
