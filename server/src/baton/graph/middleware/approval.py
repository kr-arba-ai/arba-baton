"""승인: 도구를 실행하기 직전에 규칙(domain/policy.py)으로 판단하고, 필요하면 사용자에게 묻는다.

LangChain의 `HumanInTheLoopMiddleware`는 도구 이름별로 물을지 정하고 물으면 곧바로 그래프를 멈춘다. 여기서는 명령의
내용에 따라 판단해야 하고, 동시에 도는 다른 단계를 멈추지 않아야 해서 도구 호출마다 따로 묻는다.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import ToolCallRequest
from langchain_core.messages import ToolMessage

from baton.context import RunContext
from baton.domain.policy import ALLOW, Verdict, judge_command, judge_external
from baton.graph.middleware.base import CallTool, Layer, context_of


class Approval(Layer):
    async def awrap_tool_call(self, request: ToolCallRequest, handler: CallTool) -> Any:
        context = context_of(request)
        call = request.tool_call
        verdict = _judge(context, request)
        if not verdict.ask:
            return await handler(request)
        decision = await context.services.approvals.ask(
            context,
            key=f"tool:{call['id']}",
            kind="tool",
            title=verdict.reason,
            detail={"tool": call["name"], "args": call["args"], "grant": verdict.grant},
        )
        if decision.action == "reject":
            why = f" 이유: {decision.message}" if decision.message else ""
            return ToolMessage(
                f"사용자가 허락하지 않았다.{why} 같은 일을 다시 시도하지 말고 다른 방법을 찾거나, 할 수 없으면 그렇다고 보고하라.",
                tool_call_id=call["id"],
                name=call["name"],
                status="error",
            )
        if decision.always and verdict.grant not in context.options.grants:
            context.options.grants.append(verdict.grant)
        if decision.action == "edit" and decision.args is not None:
            request = request.override(tool_call={**call, "args": decision.args})
        return await handler(request)


def _judge(context: RunContext, request: ToolCallRequest) -> Verdict:
    options, call = context.options, request.tool_call
    if call["name"] == "run_command":
        return judge_command(str(call["args"].get("command", "")), options.approval, options.grants)
    about = (request.tool.metadata if request.tool else None) or {}
    if "mcp_server" in about:
        return judge_external(
            call["name"], read_only=about["read_only"], trust=about["trust"], approval=options.approval, grants=options.grants
        )
    return ALLOW
