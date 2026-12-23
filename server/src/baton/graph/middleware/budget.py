"""예산: 한도에 닿으면 다음 모델 호출 전에 사용자에게 묻는다."""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import ModelRequest

from baton.context import RunContext
from baton.graph.middleware.base import CallModel, Layer


class BudgetReached(Exception):
    """사용자가 더 쓰지 않기로 했다. 단계의 실패가 아니라 작업 전체를 멈출 이유다."""


class Budget(Layer):
    async def awrap_model_call(self, request: ModelRequest[RunContext], handler: CallModel) -> Any:
        context = request.runtime.context
        meter = context.meter
        while meter.over:
            limit = meter.limit
            decision = await context.services.approvals.ask(
                context,
                key=f"budget:{limit}",
                kind="budget",
                title=f"예산 ${limit:g}에 닿았습니다. 더 쓸까요?",
                detail={"limit": limit, "spent": round(meter.cost, 4)},
            )
            if decision.action != "approve":
                raise BudgetReached(f"예산 ${limit:g}에 닿아 멈췄습니다")
            meter.limit = decision.limit or (limit or 0) * 2
        return await handler(request)
