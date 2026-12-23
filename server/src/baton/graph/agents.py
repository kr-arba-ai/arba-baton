"""에이전트 만들기.

모든 모델 호출은 여기서 만든 `create_agent`를 지난다. 그래서 예산, 개인정보, 재시도, 승인을 빠져나가는 길이 없다.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain.agents.structured_output import ProviderStrategy
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AnyMessage
from langchain_core.runnables import RunnableConfig, ensure_config
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from baton.context import RunContext, emit
from baton.domain.roles import Agent
from baton.graph.middleware import stack
from baton.tools import command, files, knowledge, people, web
from baton.tools.mcp import McpUnavailable

TOOLS: dict[str, list[BaseTool]] = {
    "read": [files.list_files, files.read_file, files.search_files],
    "write": [files.write_file, files.edit_file],
    "command": [command.run_command],
    "web": [web.fetch_url],
    "knowledge": [knowledge.search_knowledge, knowledge.read_wiki],
    "ask": [people.ask_user],
    "memory": [people.remember],
}


async def run_agent(
    context: RunContext,
    agent: Agent,
    messages: list[AnyMessage],
    *,
    prompt: str,
    schema: type[BaseModel] | None = None,
    tools: Collection[str] | None = None,
    light: bool = False,
    show: Literal["", "text", "draft"] = "",
    callbacks: list[BaseCallbackHandler] | None = None,
) -> dict[str, Any]:
    """에이전트를 끝까지 돌린다. 결과의 `messages`는 대화 전체, `structured_response`는 `schema`에 맞춘 답이다.

    `tools`는 에이전트에게 준 도구 대신 쓸 것이다. 빈 목록이면 도구 없이 답한다.
    `show`는 쓰는 동안의 글자를 화면에 어떻게 보일지다. `draft`는 만들어지는 중인 계획(JSON)이라는 뜻이다.
    `callbacks`는 그래프 밖에서 부를 때(평가의 채점)만 준다. 노드 안에서는 바깥 그래프의 추적이 저절로 이어진다.
    """
    if light:
        model = context.services.models.get(context.light_model, context.light_effort, light=True)
    else:
        spec = agent.model or context.model
        model = context.services.models.get(spec, agent.effort or context.effort(spec))
    names = agent.tools if tools is None else tools
    graph = create_agent(
        model,
        await _tools(context, names),
        system_prompt=prompt,
        middleware=stack(context, model, web=context.options.web and "web" in names, light=light),
        response_format=ProviderStrategy(schema) if schema else None,
        context_schema=RunContext,
        name=agent.id,
    )
    # 에이전트도 그래프라서 그 안에서는 노드 이름이 `model`로 바뀐다. 추적에 남길 바깥 노드의 이름을 따로 넘긴다
    node = ensure_config().get("metadata", {}).get("langgraph_node", "")
    config: RunnableConfig = {
        "metadata": {"node": node, "step_id": context.step_id, "role": agent.id, "show": show},
        "run_name": agent.name,
    }
    if callbacks:
        config["callbacks"] = callbacks
    state: Any = {"messages": messages}
    try:
        result: dict[str, Any] = await graph.ainvoke(state, config, context=context)
    except ModelCallLimitExceededError:
        if not (schema and names):
            raise
        # 거의 생각하지 않게 한 모델은 파일만 되풀이해 읽고 답을 내지 않을 때가 있다. 도구 없이 처음부터 다시 물어 답을 받는다
        return await run_agent(
            context, agent, messages, prompt=prompt, schema=schema, tools=(), light=light, show=show, callbacks=callbacks
        )
    return result


async def _tools(context: RunContext, names: Collection[str]) -> list[BaseTool]:
    allowed = [t for t in names if getattr(context.options, t, True)]  # options.web, options.knowledge로 끌 수 있다
    found: list[BaseTool] = []
    for name in allowed:
        if name.startswith("mcp:"):
            try:
                found += await context.services.mcp.tools(name.removeprefix("mcp:"))
            except McpUnavailable as error:
                emit("notice", context.step_id, level="warning", text=str(error))
        else:
            found += TOOLS.get(name, [])
    return found
