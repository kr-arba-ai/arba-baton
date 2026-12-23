"""문서 등록과 검색.

낱말 검색은 BM25를 SQL로 직접 계산하고, 임베딩을 켜면 pgvector의 거리 순위와 합친다(RRF). 별도의 검색 서버나
벡터 DB가 필요 없고, 임베딩을 끄면 모델 없이도 동작한다.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from collections import Counter
from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForRetrieverRun, CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict

from baton.db.pool import Db, clean
from baton.knowledge.text import Piece, split, terms
from baton.workspace import to_text

log = logging.getLogger(__name__)

K1, B = 1.5, 0.75  # BM25의 흔한 기본값
RRF = 60  # 두 순위를 합칠 때 1위의 힘을 누그러뜨리는 값

_BM25 = """
with asked as (select distinct unnest(%(terms)s::text[]) as term),
     total as (select count(*)::float8 as n, greatest(avg(token_count), 1)::float8 as mean from chunks),
     hits as (select t.chunk_id, t.term, t.count::float8 as tf from chunk_terms t join asked using (term)),
     seen as (select term, count(*)::float8 as df from hits group by term)
select c.id,
       sum(ln(1 + (total.n - seen.df + 0.5) / (seen.df + 0.5))
           * hits.tf * (%(k1)s + 1)
           / (hits.tf + %(k1)s * (1 - %(b)s + %(b)s * c.token_count / total.mean))) as score
  from hits join seen using (term) join chunks c on c.id = hits.chunk_id cross join total
 group by c.id order by score desc, c.id limit %(limit)s
"""


class Knowledge:
    def __init__(self, db: Db, embeddings: Embeddings | None = None, embedding_name: str = ""):
        self.db = db
        self.embeddings = embeddings if db.vector_schema else None
        self.embedding_name = embedding_name

    # 등록 ----------------------------------------------------

    async def add(self, title: str, data: bytes, media_type: str, source: str = "") -> tuple[str, bool]:
        """(문서 id, 새로 등록했는지). 내용이 같은 문서는 다시 넣지 않는다."""
        checksum = hashlib.sha256(data).hexdigest()
        if existing := await self.db.value("select id from documents where checksum = %s", (checksum,)):
            return existing, False
        document_id = uuid.uuid4().hex[:12]
        await self.db.run(
            "insert into documents (id, title, source, media_type, size, checksum) values (%s, %s, %s, %s, %s, %s)",
            (document_id, title, source, media_type, len(data), checksum),
        )
        try:
            text = await asyncio.to_thread(to_text, data, title)
            markdown = title.lower().endswith((".md", ".markdown")) or "markdown" in media_type
            pieces = await asyncio.to_thread(split, clean(text), markdown=markdown)
            await self._index(document_id, title, pieces)
        except Exception as error:
            log.warning("문서 등록 실패: %s", title, exc_info=True)
            await self.db.run("update documents set status = 'failed', error = %s where id = %s", (str(error)[:500], document_id))
        return document_id, True

    async def _index(self, document_id: str, title: str, pieces: Sequence[Piece]) -> None:
        counted = await asyncio.to_thread(lambda: [Counter(terms(f"{title}\n{p.heading}\n{p.content}")) for p in pieces])
        vectors = await self.embeddings.aembed_documents([_labelled(title, p) for p in pieces]) if self.embeddings and pieces else None
        async with self.db.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            for position, (piece, count) in enumerate(zip(pieces, counted, strict=True)):
                await cur.execute(
                    "insert into chunks (document_id, position, heading, content, token_count) values (%s, %s, %s, %s, %s) returning id",
                    (document_id, position, piece.heading, piece.content, sum(count.values())),
                )
                row = await cur.fetchone()
                assert row is not None
                if count:
                    await cur.execute(
                        "insert into chunk_terms (chunk_id, term, count) select %s, * from unnest(%s::text[], %s::int[])",
                        (row["id"], list(count), list(count.values())),
                    )
                if vectors is not None:
                    await cur.execute(
                        f"update chunks set embedding = %s::{self._vector}, embedding_model = %s where id = %s",
                        (_literal(vectors[position]), self.embedding_name, row["id"]),
                    )
            await cur.execute("update documents set status = 'ready', chunk_count = %s where id = %s", (len(pieces), document_id))

    async def remove(self, document_id: str) -> bool:
        return bool(await self.db.run("delete from documents where id = %s", (document_id,)))

    async def documents(self) -> list[dict[str, Any]]:
        return await self.db.rows("select * from documents order by created_at desc")

    async def titles(self, limit: int) -> list[str]:
        rows = await self.db.rows("select title from documents where status = 'ready' order by created_at desc limit %s", (limit,))
        return [r["title"] for r in rows]

    async def chunks(self, document_id: str) -> list[dict[str, Any]]:
        return await self.db.rows(
            "select id, position, heading, content, token_count from chunks where document_id = %s order by position", (document_id,)
        )

    # 검색 ----------------------------------------------------

    async def search(self, query: str, k: int = 6) -> list[Document]:
        ranked = [await self._by_words(query, k * 4)]
        if self.embeddings:
            ranked.append(await self._by_meaning(query, k * 4))
        score: Counter[int] = Counter()
        for ids in ranked:
            for rank, chunk_id in enumerate(ids):
                score[chunk_id] += 1 / (RRF + rank + 1)  # type: ignore[assignment]
        best = [chunk_id for chunk_id, _ in score.most_common(k)]
        rows = await self.db.rows(
            "select c.id, c.heading, c.content, c.position, d.id as document_id, d.title, d.source"
            " from chunks c join documents d on d.id = c.document_id where c.id = any(%s)",
            (best,),
        )
        by_id = {r["id"]: r for r in rows}
        return [
            Document(page_content=row["content"], metadata={k: v for k, v in row.items() if k != "content"} | {"score": score[i]})
            for i in best
            if (row := by_id.get(i))
        ]

    async def _by_words(self, query: str, limit: int) -> list[int]:
        words = await asyncio.to_thread(terms, query)
        rows = await self.db.rows(_BM25, {"terms": words, "k1": K1, "b": B, "limit": limit}) if words else []
        return [r["id"] for r in rows]

    async def _by_meaning(self, query: str, limit: int) -> list[int]:
        assert self.embeddings is not None
        vector = _literal(await self.embeddings.aembed_query(query))
        rows = await self.db.rows(
            f"select id from chunks where embedding_model = %s order by embedding operator({self._quoted}.<=>) %s::{self._vector} limit %s",
            (self.embedding_name, vector, limit),
        )
        return [r["id"] for r in rows]

    def as_retriever(self, k: int = 6) -> KnowledgeRetriever:
        return KnowledgeRetriever(knowledge=self, k=k)

    @property
    def _quoted(self) -> str:
        schema = (self.db.vector_schema or "public").replace('"', '""')
        return f'"{schema}"'

    @property
    def _vector(self) -> str:
        return f"{self._quoted}.vector"


class KnowledgeRetriever(BaseRetriever):
    """LangChain 표준 검색기. 추적 기록에 검색 단계로 남고 다른 체인에도 끼울 수 있다."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    knowledge: Knowledge
    k: int = 6

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        raise NotImplementedError("비동기 호출(ainvoke)만 지원합니다")

    async def _aget_relevant_documents(self, query: str, *, run_manager: AsyncCallbackManagerForRetrieverRun) -> list[Document]:
        return await self.knowledge.search(query, self.k)


def _labelled(title: str, piece: Piece) -> str:
    """조각만 떼어 놓으면 무슨 문서의 어디인지 알 수 없어서 제목을 함께 임베딩한다."""
    return "\n".join(filter(None, (title, piece.heading, piece.content)))


def _literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in vector) + "]"
