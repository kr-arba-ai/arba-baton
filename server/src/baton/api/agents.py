"""에이전트(역할) 고치기."""

from __future__ import annotations

import secrets
from dataclasses import asdict
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from baton.api.deps import App, ShortText, Text
from baton.container import Container
from baton.domain.plan import slug
from baton.domain.roles import STAFF, TOOLSETS, Agent
from baton.llm.registry import split_spec

router = APIRouter(prefix="/api/agents", tags=["에이전트"])


class AgentBody(BaseModel):
    name: ShortText
    summary: ShortText = Field(description="총괄이 일을 맡길 때 보는 한 줄 소개")
    prompt: Text
    tools: list[str] = Field(default_factory=list)
    model: str = ""
    effort: Literal["", "low", "medium", "high", "xhigh", "max"] = ""
    enabled: bool = True


@router.get("")
async def list_agents(app: App) -> dict[str, Any]:
    """에이전트와 줄 수 있는 도구."""
    agents, changed = await app.config.agents(), await app.config.changed_agents()
    servers = await app.db.rows("select name from mcp_servers where enabled order by name")
    return {
        "agents": [asdict(a) | {"changed": a.id in changed, "staff": a.id in STAFF} for a in agents.values()],
        "toolsets": TOOLSETS | {f"mcp:{s['name']}": f"MCP 서버 {s['name']}의 도구" for s in servers},
    }


@router.post("", status_code=201)
async def create_agent(app: App, body: AgentBody) -> dict[str, str]:
    """에이전트를 더한다."""
    taken = await app.config.agents()
    agent_id = slug(body.name) or f"agent_{secrets.token_hex(2)}"
    if agent_id in taken:
        agent_id = f"{agent_id}_{secrets.token_hex(2)}"
    await _save(app, agent_id, body, position=60)
    return {"id": agent_id}


@router.put("/{agent_id}", status_code=204)
async def update_agent(app: App, agent_id: str, body: AgentBody) -> None:
    """에이전트를 고친다."""
    agent = (await app.config.agents()).get(agent_id)
    if agent is None:
        raise HTTPException(404, "없는 에이전트입니다")
    await _save(app, agent_id, body, builtin=agent.builtin, position=agent.position)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(app: App, agent_id: str) -> None:
    """직접 만든 에이전트는 지우고, 기본 에이전트는 처음 모습으로 되돌린다."""
    await app.config.forget_agent(agent_id)


async def _save(app: Container, agent_id: str, body: AgentBody, *, position: int, builtin: bool = False) -> None:
    if unknown := [t for t in body.tools if t not in TOOLSETS and not t.startswith("mcp:")]:
        raise HTTPException(422, f"없는 도구입니다: {', '.join(unknown)}")
    if body.model:
        split_spec(body.model)
    values: dict[str, Any] = {**body.model_dump(), "tools": tuple(body.tools)}
    await app.config.save_agent(Agent(id=agent_id, position=position, builtin=builtin, **values))
