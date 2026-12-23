"""모든 에이전트가 똑같이 쓰는 미들웨어. 앞에 있을수록 바깥쪽이다."""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelFallbackMiddleware,
    ModelRefusalMiddleware,
    ModelRetryMiddleware,
    ToolCallRequest,
    ToolErrorMiddleware,
)
from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware
from langchain_core.language_models import BaseChatModel

from baton.context import RunContext
from baton.graph.middleware.approval import Approval
from baton.graph.middleware.budget import Budget, BudgetReached
from baton.graph.middleware.privacy import Privacy
from baton.graph.middleware.summary import summarization
from baton.graph.middleware.timeline import Timeline
from baton.graph.middleware.web import WebTools
from baton.llm.errors import MODEL_FAILED, retryable

__all__ = ["BudgetReached", "stack"]

# 에이전트 한 번 실행에서 모델을 부를 수 있는 횟수. 끝나지 않는 반복을 막는 안전장치다
MAX_MODEL_CALLS = 60
MAX_LIGHT_CALLS = 8  # 확인처럼 가벼운 일은 보통 세 번 안에 끝난다


def stack(context: RunContext, model: BaseChatModel, *, web: bool, light: bool) -> list[AgentMiddleware[Any, Any, Any]]:
    fallbacks = [
        context.services.models.get(spec, context.fallback_efforts.get(spec) or context.effort(spec)) for spec in context.fallback_models
    ]
    return [
        ModelCallLimitMiddleware(run_limit=MAX_LIGHT_CALLS if light else MAX_MODEL_CALLS, exit_behavior="error"),
        summarization(context, model),
        # 사용자를 기다리며 멈추는 신호(interrupt)도 예외라서, 예외를 보고 다시 시도하는 미들웨어보다 바깥에 있어야 한다.
        Budget(),
        Privacy(),
        Approval(),
        Timeline(),
        *([ModelFallbackMiddleware(*fallbacks, fallback_on=MODEL_FAILED)] if fallbacks else []),
        ModelRefusalMiddleware(),
        ModelRetryMiddleware(max_retries=3, retry_on=retryable, on_failure="error"),
        # 여기부터는 지금 부르는 모델에 따라 달라지므로 대체 모델 처리보다 안쪽에 둔다.
        *([WebTools()] if web else []),
        AnthropicPromptCachingMiddleware(unsupported_model_behavior="ignore"),
        ToolErrorMiddleware(_explain),
    ]


def _explain(error: Exception, request: ToolCallRequest) -> str:
    """도구의 실패는 모델에게 알려 다른 방법을 찾게 한다."""
    return f"실패: {str(error) or type(error).__name__}"
