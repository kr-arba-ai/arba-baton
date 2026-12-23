"""`ChatClaudeCode`: Claude Code CLI를 감싼 LangChain 채팅 모델.

`create_agent`, `with_structured_output`, 토큰 스트리밍, 사용량 집계가 다른 LangChain 모델과 똑같이 동작한다.
도구는 LangGraph가 실행한다. CLI는 글을 쓰고 어떤 도구를 부를지 고르는 일만 한다.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from operator import itemgetter
from pathlib import Path
from typing import Any

import mcp_types as types
import orjson
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models import BaseChatModel, LangSmithParams, LanguageModelInput
from langchain_core.language_models.chat_models import agenerate_from_stream
from langchain_core.language_models.model_profile import ModelProfile
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolCallChunk
from langchain_core.messages.ai import UsageMetadata
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda, RunnableMap, RunnablePassthrough
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_function
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from baton.llm.claude_code.pool import ClaudeCodeRuntime
from baton.llm.claude_code.session import (
    CallDelta,
    Event,
    Retrying,
    ServerTool,
    SessionConfig,
    Text,
    Thinking,
    TurnEnd,
    Usage,
)
from baton.llm.claude_code.transcript import split_system

SERVER_TOOLS = {"web_search": "WebSearch", "web_fetch": "WebFetch"}
MAX_RESULT_CHARS = 200_000


class ChatClaudeCode(BaseChatModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, populate_by_name=True)

    model: str
    reasoning_effort: str | None = Field(default=None, alias="effort")
    cli: str = "claude"
    cwd: Path = Path("data/claude")
    runtime: ClaudeCodeRuntime = Field(exclude=True, repr=False)

    @property
    def _llm_type(self) -> str:
        return "claude-code"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"model": self.model, "effort": self.reasoning_effort}

    def _resolve_model_profile(self) -> ModelProfile:
        return {"max_input_tokens": 200_000, "tool_calling": True, "structured_output": True, "image_inputs": True}

    def _get_ls_params(self, stop: list[str] | None = None, **kwargs: Any) -> LangSmithParams:
        return LangSmithParams(ls_provider="anthropic", ls_model_name=self.model, ls_model_type="chat")

    # 연결 ----------------------------------------------------

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        """`{"type": "web_search"}`처럼 적은 도구는 CLI가 스스로 실행한다. 나머지는 LangGraph가 실행한다.

        `response_format`은 `create_agent`의 `ProviderStrategy`가 넘기는 값이다.
        """
        own: list[dict[str, Any]] = []
        server: list[str] = []
        for tool in tools:
            if isinstance(tool, dict) and tool.get("type") in SERVER_TOOLS:
                server.append(SERVER_TOOLS[tool["type"]])
            else:
                own.append(convert_to_openai_function(tool))
        if response_format := kwargs.pop("response_format", None):
            kwargs["json_schema"] = response_format["json_schema"]["schema"]
        return self.bind(tools=own, server_tools=sorted(server), **kwargs)

    def with_structured_output(
        self, schema: dict[str, Any] | type, *, include_raw: bool = False, **kwargs: Any
    ) -> Runnable[LanguageModelInput, Any]:
        """스키마에 맞는 값. 맞지 않으면 CLI가 스스로 다시 시도한다. 쓰는 동안의 JSON은 글자로 스트리밍된다."""
        spec = convert_to_openai_function(schema)
        model = self.bind(json_schema=spec["parameters"])
        parse = RunnableLambda(lambda message: _parse(schema, message))
        if not include_raw:
            return model | parse
        parsed = RunnablePassthrough.assign(parsed=itemgetter("raw") | parse, parsing_error=lambda _: None)
        failed = RunnablePassthrough.assign(parsed=lambda _: None)
        return RunnableMap(raw=model) | parsed.with_fallbacks([failed], exception_key="parsing_error")

    # 호출 ----------------------------------------------------

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise NotImplementedError("비동기 호출(ainvoke, astream)만 지원합니다")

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
        system, history = split_system(messages)
        config = SessionConfig(
            cli=self.cli,
            model=self.model,
            effort=str(kwargs.get("reasoning_effort") or self.reasoning_effort or ""),
            system=system,
            tools=tuple(_tool(spec) for spec in kwargs.get("tools") or ()),
            server_tools=tuple(kwargs.get("server_tools") or ()),
            schema=kwargs.get("json_schema"),
            cwd=self.cwd,
        )
        session, warm = await self.runtime.checkout(config, history)
        total: AIMessageChunk | None = None
        try:
            async for event in session.turn():
                message = _chunk(event, warm)
                total = message if total is None else total + message
                chunk = ChatGenerationChunk(message=message)
                if run_manager:
                    await run_manager.on_llm_new_token(message.text, chunk=chunk)
                yield chunk
        except BaseException:
            await self.runtime.discard(session)
            raise
        if total is not None and (session.pending or not config.schema):
            await self.runtime.checkin(session, [*history, total])
        else:  # 구조화 출력은 한 번 받으면 끝이라 이어 쓸 일이 없다
            await self.runtime.discard(session)


def _tool(spec: Mapping[str, Any]) -> types.Tool:
    """읽기 전용으로 표시하면 CLI가 여러 호출을 한꺼번에 보낸다. 실제 권한은 LangGraph 쪽 미들웨어가 본다."""
    return types.Tool(
        name=spec["name"],
        description=spec.get("description") or spec["name"],
        input_schema=spec.get("parameters") or {"type": "object", "properties": {}},
        annotations=types.ToolAnnotations(read_only_hint=True),
        _meta={"anthropic/maxResultSizeChars": MAX_RESULT_CHARS},
    )


def _chunk(event: Event, warm: bool) -> AIMessageChunk:
    match event:
        case Text(text):
            return AIMessageChunk(content=text)
        case Thinking(tokens):
            return AIMessageChunk(content="", additional_kwargs={"thinking_tokens": tokens})
        case CallDelta(index, call_id, name, args):
            return AIMessageChunk(content="", tool_call_chunks=[ToolCallChunk(name=name, args=args, id=call_id, index=index)])
        case ServerTool():
            record = {"id": event.id, "name": event.name, "args": event.args, "output": event.output, "is_error": event.is_error}
            return AIMessageChunk(content="", additional_kwargs={"server_tools": [record]})
        case Retrying(attempt, reason):
            return AIMessageChunk(content="", additional_kwargs={"retries": [{"attempt": attempt, "reason": reason}]})
        case TurnEnd(stop_reason, model, usage, structured):
            extra = {} if structured is None else {"structured": orjson.dumps(structured).decode()}
            return AIMessageChunk(
                content="",
                additional_kwargs=extra,
                usage_metadata=_usage(usage),
                response_metadata={
                    "model_name": model,
                    "model_provider": "claude-code",
                    "stop_reason": stop_reason,
                    "session": "warm" if warm else "cold",
                },
                chunk_position="last",
            )


def _usage(usage: Usage) -> UsageMetadata:
    """LangChain 규약에 따라 `input_tokens`는 캐시에서 읽거나 쓴 양까지 더한 전체다."""
    created = usage.cache_5m + usage.cache_1h
    total_in = usage.input + usage.cache_read + created
    details: dict[str, int] = {"cache_read": usage.cache_read, "cache_creation": 0}
    details["ephemeral_5m_input_tokens"] = usage.cache_5m
    details["ephemeral_1h_input_tokens"] = usage.cache_1h
    return UsageMetadata(
        input_tokens=total_in,
        output_tokens=usage.output,
        total_tokens=total_in + usage.output,
        input_token_details=details,  # type: ignore[typeddict-item]
        output_token_details={"reasoning": usage.thinking},
    )


def _parse(schema: dict[str, Any] | type, message: AIMessage) -> Any:
    raw = message.additional_kwargs.get("structured")
    try:
        value = orjson.loads(raw if raw is not None else message.text)
        if isinstance(schema, type) and issubclass(schema, BaseModel):
            return schema.model_validate(value)
        return value
    except (orjson.JSONDecodeError, ValidationError) as error:
        raise OutputParserException(f"모델의 답이 정한 모양과 다릅니다: {error}", llm_output=message.text) from error
