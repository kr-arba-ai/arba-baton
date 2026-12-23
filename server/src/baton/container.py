"""앱에 하나씩 있는 것들을 만들고 서로 잇는다. 웹 서버, CLI, 시험이 모두 이것을 쓴다."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from typing import Any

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
from baton.domain.wiki import WikiPage, WikiPlan
from baton.evals.checks import Judgement
from baton.evals.runner import EvalRunner
from baton.graph.ask import build_ask_graph
from baton.graph.build import build_graph
from baton.graph.wiki import build_wiki_graph
from baton.knowledge.service import Knowledge
from baton.knowledge.wiki import Wiki
from baton.llm.registry import ModelRegistry
from baton.runtime.approvals import Approvals
from baton.runtime.bus import Bus
from baton.runtime.librarian import Librarian
from baton.runtime.manager import RunManager
from baton.tools.mcp import McpHub

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Container:
    settings: Settings
    db: Db
    bus: Bus
    config: Config
    runs: Runs
    services: Services
    store: AsyncPostgresStore
    graphs: Mapping[str, Any]  # 작업, 위키 정리, 묻기의 그래프
    manager: RunManager
    librarian: Librarian
    evals: EvalRunner


@asynccontextmanager
async def open_container(settings: Settings, *, models: ModelRegistry | None = None) -> AsyncIterator[Container]:
    await migrate(settings)
    async with create_pool(settings) as pool:
        async with pool.connection() as conn:
            vector_schema = await find_vector_schema(conn)
        db, bus = Db(pool, vector_schema), Bus()
        # 체크포인트에서 되살려도 되는 우리 타입. 목록에 없는 타입은 되살리지 않는다.
        serde = JsonPlusSerializer(allowed_msgpack_modules=[LeadReply, Review, StepCheck, Judgement, WikiPlan, WikiPage])
        checkpointer, store = AsyncPostgresSaver(pool, serde=serde), AsyncPostgresStore(pool)
        models = models or ModelRegistry(settings)
        services = Services(
            models=models,
            approvals=Approvals(db),
            knowledge=Knowledge(db, models.embeddings(), settings.embedding_model),
            wiki=Wiki(db),
            mcp=McpHub(db),
        )
        config, runs, graph = Config(db, settings), Runs(db), build_graph(checkpointer, store)
        others = {"ask": build_ask_graph(checkpointer, store), "wiki": build_wiki_graph(checkpointer)}
        manager = RunManager(settings, db, bus, runs, config, services, graph, others)
        evals, librarian = EvalRunner(db, manager), Librarian(config, runs, services, manager)
        embedding = asyncio.create_task(_embed(services.knowledge), name="baton-embed")
        try:
            yield Container(settings, db, bus, config, runs, services, store, {"run": graph, **others}, manager, librarian, evals)
        finally:
            embedding.cancel()
            with suppress(asyncio.CancelledError):
                await embedding
            await evals.close()
            await manager.close()
            await services.mcp.close()
            await models.close()


async def _embed(knowledge: Knowledge) -> None:
    """임베딩을 켜기 전에 등록한 문서도 뜻으로 찾을 수 있게, 켜질 때 뒤에서 채운다."""
    try:
        if count := await knowledge.embed_missing():
            log.info("문서 조각 %d개의 임베딩을 새로 만들었습니다", count)
    except Exception as error:  # 임베딩 모델이 답하지 않아도 낱말로는 찾을 수 있다
        log.warning("문서의 임베딩을 만들지 못했습니다: %s", error)
