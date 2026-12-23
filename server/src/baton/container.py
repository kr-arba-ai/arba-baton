"""앱에 하나씩 있는 것들을 만들고 서로 잇는다. 웹 서버, CLI, 시험이 모두 이것을 쓴다."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.store.postgres.aio import AsyncPostgresStore

from baton.config import Settings
from baton.context import Services
from baton.db.config import Config
from baton.db.migrate import find_vector_schema, migrate
from baton.db.pool import Db, create_pool
from baton.db.runs import Runs
from baton.domain.plan import LeadReply, Review, StepCheck
from baton.evals.checks import Judgement
from baton.evals.runner import EvalRunner
from baton.graph.build import Graph, build_graph
from baton.knowledge.service import Knowledge
from baton.llm.registry import ModelRegistry
from baton.runtime.approvals import Approvals
from baton.runtime.bus import Bus
from baton.runtime.manager import RunManager
from baton.tools.mcp import McpHub


@dataclass(frozen=True)
class Container:
    settings: Settings
    db: Db
    bus: Bus
    config: Config
    runs: Runs
    services: Services
    store: AsyncPostgresStore
    graph: Graph
    manager: RunManager
    evals: EvalRunner


@asynccontextmanager
async def open_container(settings: Settings, *, models: ModelRegistry | None = None) -> AsyncIterator[Container]:
    await migrate(settings)
    async with create_pool(settings) as pool:
        async with pool.connection() as conn:
            vector_schema = await find_vector_schema(conn)
        db, bus = Db(pool, vector_schema), Bus()
        # 체크포인트에서 되살려도 되는 우리 타입. 목록에 없는 타입은 되살리지 않는다.
        serde = JsonPlusSerializer(allowed_msgpack_modules=[LeadReply, Review, StepCheck, Judgement])
        checkpointer, store = AsyncPostgresSaver(pool, serde=serde), AsyncPostgresStore(pool)
        models = models or ModelRegistry(settings)
        services = Services(
            models=models,
            approvals=Approvals(db),
            knowledge=Knowledge(db, models.embeddings(), settings.embedding_model),
            mcp=McpHub(db),
        )
        config, runs, graph = Config(db, settings), Runs(db), build_graph(checkpointer, store)
        manager = RunManager(settings, db, bus, runs, config, services, graph)
        evals = EvalRunner(db, manager)
        try:
            yield Container(settings, db, bus, config, runs, services, store, graph, manager, evals)
        finally:
            await evals.close()
            await manager.close()
            await services.mcp.close()
            await models.close()
