"""낱말로 찾기(BM25)를 SQL로 계산한다. 문서 조각과 위키 글이 같은 식을 쓴다."""

from __future__ import annotations

import asyncio
from typing import Any

from baton.db.pool import Db
from baton.knowledge.text import terms

K1, B = 1.5, 0.75  # BM25의 흔한 기본값


def _bm25(items: str, words: str, owner: str) -> str:
    return f"""
with asked as (select distinct unnest(%(terms)s::text[]) as term),
     total as (select count(*)::float8 as n, greatest(avg(token_count), 1)::float8 as mean from {items}),
     hits as (select t.{owner} as id, t.term, t.count::float8 as tf from {words} t join asked using (term)),
     seen as (select term, count(*)::float8 as df from hits group by term)
select i.id,
       sum(ln(1 + (total.n - seen.df + 0.5) / (seen.df + 0.5))
           * hits.tf * (%(k1)s + 1)
           / (hits.tf + %(k1)s * (1 - %(b)s + %(b)s * i.token_count / total.mean))) as score
  from hits join seen using (term) join {items} i on i.id = hits.id cross join total
 group by i.id order by score desc, i.id limit %(limit)s
"""


CHUNKS = _bm25("chunks", "chunk_terms", "chunk_id")
PAGES = _bm25("wiki_pages", "wiki_terms", "page_id")


async def by_words(db: Db, sql: str, query: str, limit: int) -> list[Any]:
    """질문과 낱말이 많이 겹치는 것부터 id를 돌려준다."""
    words = await asyncio.to_thread(terms, query)
    rows = await db.rows(sql, {"terms": words, "k1": K1, "b": B, "limit": limit}) if words else []
    return [r["id"] for r in rows]
