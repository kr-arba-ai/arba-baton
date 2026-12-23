"""웹 도구를 지금 부르는 모델에 맞춘다.

제공자마다 스스로 실행하는 웹 검색 도구의 모양이 다르다. 대체 모델로 넘어가 제공자가 바뀌어도 맞는 도구가 붙도록 호출할 때마다 정한다.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import ModelRequest
from langchain_core.tools import BaseTool

from baton.context import RunContext
from baton.graph.middleware.base import CallModel, Layer
from baton.llm.registry import SPEC


class WebTools(Layer):
    async def awrap_model_call(self, request: ModelRequest[RunContext], handler: CallModel) -> Any:
        models = request.runtime.context.services.models
        server = models.web_tools((request.model.metadata or {})[SPEC])
        tools = request.tools
        if any("fetch" in tool["type"] for tool in server):  # 제공자가 페이지도 읽어 주면 같은 일을 하는 우리 도구는 뺀다
            tools = [t for t in tools if not (isinstance(t, BaseTool) and t.name == "fetch_url")]
        return await handler(request.override(tools=[*tools, *server]))
