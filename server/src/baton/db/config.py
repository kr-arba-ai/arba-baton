"""화면에서 바꾸는 설정과 에이전트. 바꾸지 않은 것은 코드의 기본값을 쓴다."""

from __future__ import annotations

from typing import Any

from baton.config import Settings
from baton.db.pool import Db, js
from baton.domain.roles import BUILTIN, STAFF, Agent


class Config:
    def __init__(self, db: Db, settings: Settings):
        self._db, self._env = db, settings

    # 설정 ----------------------------------------------------

    async def values(self) -> dict[str, Any]:
        """`.env`의 기본값 위에 화면에서 바꾼 값을 덮는다."""
        saved = {r["key"]: r["value"] for r in await self._db.rows("select key, value from settings")}
        base = {
            "default_model": self._env.default_model,
            "light_model": self._env.light_model,
            "light_effort": "",  # 가벼운 모델이 생각할 정도. 비어 있으면 얕게
            "fallback_models": [m.strip() for m in self._env.fallback_models.split(",") if m.strip()],
            "fallback_efforts": {},  # 대신 쓸 때 생각할 정도. 적지 않은 모델은 `efforts`대로
            "efforts": {},  # 모델마다 정해 둔, 평소 생각할 정도
            "options": {},  # 입력창의 기본 선택
            "prices": {},  # 직접 적은 단가
            "knowledge_model": "",  # 지식에 답하고 위키를 정리할 모델. 비어 있으면 기본 모델
            "knowledge_effort": "",  # 그 모델이 생각할 정도. 비어 있으면 `efforts`대로
            "wiki_auto": False,  # 문서를 등록하면 바로 위키에 반영할지. 모델 사용량이 드는 일이라 처음에는 꺼 둔다
            "wiki_rules": "",  # 위키 글을 어떻게 쓸지 사용자가 정한 것
        }
        return base | {k: v for k, v in saved.items() if k in base}

    async def save(self, values: dict[str, Any]) -> None:
        for key, value in values.items():
            await self._db.run(
                "insert into settings (key, value) values (%s, %s) on conflict (key) do update set value = excluded.value, updated_at = now()",
                (key, js(value)),
            )

    # 에이전트 ------------------------------------------------

    async def agents(self) -> dict[str, Agent]:
        """기본 팀 위에 화면에서 고치거나 만든 것을 덮는다. 고치지 않은 기본 에이전트는 프로그램을 올리면 함께 나아진다."""
        rows = await self._db.rows("select id, name, summary, prompt, tools, model, effort, enabled, position from agents")
        builtin = {a.id: a for a in BUILTIN}
        saved = {r["id"]: Agent(**{**r, "tools": tuple(r["tools"])}, builtin=r["id"] in builtin) for r in rows}
        return dict(sorted((builtin | saved).items(), key=lambda item: item[1].position))

    async def changed_agents(self) -> set[str]:
        return {r["id"] for r in await self._db.rows("select id from agents")}

    async def save_agent(self, agent: Agent) -> None:
        enabled = agent.enabled or agent.id in STAFF  # 총괄과 검토가 없으면 작업이 돌지 않는다
        await self._db.run(
            "insert into agents (id, name, summary, prompt, model, effort, tools, enabled, builtin, position)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (id) do update set name = excluded.name,"
            " summary = excluded.summary, prompt = excluded.prompt, model = excluded.model, effort = excluded.effort,"
            " tools = excluded.tools, enabled = excluded.enabled, position = excluded.position, updated_at = now()",
            (
                agent.id,
                agent.name,
                agent.summary,
                agent.prompt,
                agent.model,
                agent.effort,
                list(agent.tools),
                enabled,
                agent.builtin,
                agent.position,
            ),
        )

    async def forget_agent(self, agent_id: str) -> None:
        """직접 만든 에이전트는 지우고, 기본 에이전트는 처음 모습으로 되돌린다."""
        await self._db.run("delete from agents where id = %s", (agent_id,))
