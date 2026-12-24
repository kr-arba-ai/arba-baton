"""설정, 모델, 사용량, 그래프 구조, 상태 확인."""

from __future__ import annotations

import asyncio
from importlib.metadata import version
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

import baton
from baton.api.deps import App
from baton.domain.effort import Effort, Level
from baton.domain.policy import RunOptions
from baton.llm.pricing import find_price
from baton.llm.registry import split_spec

router = APIRouter(prefix="/api", tags=["시스템"])

PACKAGES = ("langgraph", "langgraph-checkpoint-postgres", "langchain", "langchain-core", "fastapi", "fastmcp", "kiwipiepy")


class PriceBody(BaseModel):
    input: float = Field(ge=0, description="100만 토큰당 달러")
    output: float = Field(ge=0)
    cache_read: float | None = Field(None, ge=0)


class SettingsBody(BaseModel):
    default_model: str | None = None
    light_model: str | None = None
    light_effort: Effort | None = Field(None, description="가벼운 모델이 생각할 정도. 빈 글이면 얕게")
    fallback_models: list[str] | None = None
    fallback_efforts: dict[str, Level] | None = Field(None, description="대신 쓸 때 생각할 정도. 적지 않은 모델은 `efforts`대로")
    efforts: dict[str, Level] | None = Field(None, description="모델마다 평소 생각할 정도. 적지 않은 모델은 그 모델의 기본대로")
    options: RunOptions | None = None
    prices: dict[str, PriceBody] | None = None
    knowledge_model: str | None = Field(None, description="지식에 답하고 위키를 정리할 모델. 빈 글이면 기본 모델")
    knowledge_effort: Effort | None = None
    wiki_auto: bool | None = Field(None, description="문서를 등록하면 바로 위키에 반영한다")
    wiki_rules: str | None = Field(None, max_length=4000, description="위키 글을 쓸 때 지킬 것")


@router.get("/health")
async def health(app: App) -> dict[str, Any]:
    """서버와 DB가 살아 있는지."""
    await app.db.value("select 1")
    return {"ok": True, "version": baton.__version__, "busy": app.manager.busy}


@router.get("/settings")
async def get_settings(app: App) -> dict[str, Any]:
    """새 작업의 기본값과 서버 정보."""
    values = await app.config.values()
    values["options"] = RunOptions(**values["options"]).model_dump(exclude={"grants"})
    done, chunks = await app.services.knowledge.embedded()
    about = {
        "version": baton.__version__,
        "schema": app.settings.db_schema,
        "data_dir": str(app.settings.data_dir),
        "embedding_model": app.settings.embedding_model,
        "embedding_error": app.services.knowledge.embedding_error,
        "embedded": done,
        "chunks": chunks,
        "vector": bool(app.db.vector_schema),
    }
    return values | {"about": about}


@router.patch("/settings", status_code=204)
async def save_settings(app: App, body: SettingsBody) -> None:
    """새 작업의 기본값을 바꾼다. 보낸 것만 바뀐다."""
    values = body.model_dump(exclude_none=True)
    named = [values.get("default_model"), values.get("light_model"), values.get("knowledge_model")]
    for key in ("fallback_models", "fallback_efforts", "efforts"):
        named += values.get(key, [])
    for spec in filter(None, named):
        split_spec(spec)
    if body.options:
        # 작업마다 고르는 것은 빼고 저장한다. 모델과 정도의 기본값은 `default_model`과 `efforts`에 따로 있다
        values["options"] = body.options.model_dump(exclude={"model", "effort", "grants"})
    await app.config.save(values)


@router.get("/models")
async def list_models(app: App, fresh: bool = False) -> list[dict[str, Any]]:
    """제공자마다 쓸 수 있는지와 고를 수 있는 모델."""
    custom = (await app.config.values())["prices"]
    out = []
    for provider in await app.services.models.catalog(fresh=fresh):
        out.append(provider | {"models": [model | {"price": _price(model["id"], custom)} for model in provider["models"]]})
    return out


def _price(spec: str, custom: dict[str, Any]) -> dict[str, float] | None:
    price = find_price(spec, custom)
    return {"input": price.input, "output": price.output} if price else None


@router.get("/usage")
async def usage(app: App, days: Annotated[int, Query(ge=1, le=365)] = 30) -> dict[str, Any]:
    """모델 호출 기록을 날짜, 모델, 역할, 작업별로 더한다."""
    columns = """count(*) as calls, count(*) filter (where status = 'error') as errors,
                 sum(input_tokens)::bigint as input_tokens, sum(cached_tokens)::bigint as cached_tokens,
                 sum(output_tokens)::bigint as output_tokens, coalesce(sum(cost_usd), 0)::float8 as cost_usd"""
    since = "created_at >= date_trunc('day', now()) - make_interval(days => %s - 1)"

    async def by(expression: str, order: str) -> list[dict[str, Any]]:
        return await app.db.rows(
            f"select {expression} as key, {columns} from model_calls where {since} group by 1 order by {order}", (days,)
        )

    total, by_day, by_model, by_role, by_run = await asyncio.gather(
        app.db.row(
            f"""select {columns}, percentile_disc(0.5) within group (order by duration_ms) as p50_ms,
                       percentile_disc(0.95) within group (order by duration_ms) as p95_ms,
                       percentile_disc(0.5) within group (order by first_token_ms) as p50_first_ms,
                       count(distinct run_id) as runs
                  from model_calls where {since}""",
            (days,),
        ),
        by("to_char(created_at, 'YYYY-MM-DD')", "1"),
        by("model", "cost_usd desc, calls desc"),
        by("role", "cost_usd desc, calls desc"),
        app.db.rows(
            f"""select r.id, r.title, r.source, m.* from (select run_id, {columns} from model_calls where {since} group by run_id
                 order by cost_usd desc, calls desc limit 10) m join runs r on r.id = m.run_id order by cost_usd desc""",
            (days,),
        ),
    )
    return {"total": total, "by_day": by_day, "by_model": by_model, "by_role": by_role, "by_run": by_run}


@router.get("/graph")
async def graph(app: App) -> dict[str, Any]:
    """지금 돌고 있는 LangGraph 그래프들 그대로의 구조. 그림을 따로 그려 두지 않아 코드와 어긋날 일이 없다."""
    versions = {name: version(name) for name in PACKAGES} | {"postgresql": await app.db.value("show server_version")}
    return {"graphs": {name: _shape(graph) for name, graph in app.graphs.items()}, "versions": versions}


def _shape(graph: Any) -> dict[str, Any]:
    drawn = graph.get_graph(xray=1)
    return {
        "nodes": [{"id": n.id, "name": n.name} for n in drawn.nodes.values()],
        "edges": [{"source": e.source, "target": e.target, "conditional": e.conditional} for e in drawn.edges],
        "mermaid": drawn.draw_mermaid(),
    }
