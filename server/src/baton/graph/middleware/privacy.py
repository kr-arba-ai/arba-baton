"""개인정보: 모델로 나가는 글은 모두 여기서 가리고, 작업 폴더에 쓰는 글은 여기서 되돌린다."""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import ModelRequest, ToolCallRequest
from langchain_core.messages import AIMessage, BaseMessage

from baton.context import RunContext
from baton.graph.middleware.base import CallModel, CallTool, Layer, context_of
from baton.guard.vault import Vault

# 이 PC의 작업 폴더만 다루는 도구. 다른 도구(명령, 웹, MCP)에는 표식을 그대로 넘겨 원래 값이 밖으로 나가지 않게 한다.
LOCAL_TOOLS = {"read_file", "list_files", "search_files", "write_file", "edit_file"}


class Privacy(Layer):
    async def awrap_model_call(self, request: ModelRequest[RunContext], handler: CallModel) -> Any:
        vault = request.runtime.context.vault
        if vault.enabled:
            system = request.system_message
            request = request.override(
                messages=[_masked(vault, m) for m in request.messages],
                system_message=_masked(vault, system) if system else None,
            )
            await vault.save()
        return await handler(request)

    async def awrap_tool_call(self, request: ToolCallRequest, handler: CallTool) -> Any:
        call = request.tool_call
        if call["name"] in LOCAL_TOOLS:
            request = request.override(tool_call={**call, "args": context_of(request).vault.unmask_all(call["args"])})
        return await handler(request)


def _masked[M: BaseMessage](vault: Vault, message: M) -> M:
    if isinstance(message, AIMessage):  # 모델이 쓴 글이라 모델이 모르는 값이 있을 수 없다. 서명된 생각 블록도 건드리지 않는다
        return message
    content = message.content
    if isinstance(content, str):
        masked: Any = vault.mask(content)
    else:
        masked = [
            {**b, "text": vault.mask(b["text"])}
            if isinstance(b, dict) and isinstance(b.get("text"), str)
            else vault.mask(b)
            if isinstance(b, str)
            else b
            for b in content
        ]
    return message if masked == content else message.model_copy(update={"content": masked})
