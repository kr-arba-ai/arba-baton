"""이 앱의 미들웨어가 함께 쓰는 타입."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, cast

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse, ToolCallRequest

from baton.context import RunContext

type CallModel = Callable[[ModelRequest[RunContext]], Awaitable[ModelResponse[Any]]]
type CallTool = Callable[[ToolCallRequest], Awaitable[Any]]


class Layer(AgentMiddleware[AgentState[Any], RunContext, Any]):
    """실행 문맥이 `RunContext` 인 미들웨어."""


def context_of(request: ToolCallRequest) -> RunContext:
    return cast(RunContext, request.runtime.context)
