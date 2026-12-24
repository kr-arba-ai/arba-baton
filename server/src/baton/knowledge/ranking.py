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
     seen as (select term, count(*)::float8 as df from hits group by term),
     weights as (select term, ln(1 + (total.n - coalesce(seen.df, 0) + 0.5) / (coalesce(seen.df, 0) + 0.5)) as weight
                   from asked left join seen using (term) cross join total)
select i.id, sum(weight) / (select sum(weight) from weights) as covered,
       sum(weight
           * hits.tf * (%(k1)s + 1)
           / (hits.tf + %(k1)s * (1 - %(b)s + %(b)s * i.token_count / total.mean))) as score
  from hits join weights using (term) join {items} i on i.id = hits.id cross join total
 group by i.id order by score desc, i.id limit %(limit)s
"""


CHUNKS = _bm25("chunks", "chunk_terms", "chunk_id")
PAGES = _bm25("wiki_pages", "wiki_terms", "page_id")

# 위키에 넣은 다른 문서에서 같은 이야기를 하는 조각. 겹치는 낱말을 드물수록 무겁게 세어, 둘 중 짧은 쪽에 견준다. 그래서
# 긴 글의 한 대목과 짧은 글이 같은 말을 해도 찾는다. 문서가 많아도 빠르도록 상대의 무게는 낱말 수로 어림하고, 여기저기 나오는
# 낱말은 세지 않는다.
ALIKE = """
with mine as (select id from chunks where document_id = %(document)s and position = any(%(positions)s::int[])),
     total as (select count(*)::float8 as n from chunks),
     words as (select a.chunk_id as mine, a.term, ln(1 + (total.n - f.df + 0.5) / (f.df + 0.5)) as weight
                 from mine join chunk_terms a on a.chunk_id = mine.id cross join total
                 cross join lateral (select count(*)::float8 as df from chunk_terms t where t.term = a.term) f
                where f.df <= greatest(200, total.n / 10)),
     sizes as (select mine, count(*) as words, avg(weight) as mean from words group by mine),
     pairs as (select w.mine, t.chunk_id as other, sum(w.weight) as shared
                 from words w join chunk_terms t using (term) group by w.mine, t.chunk_id having count(*) >= %(shared)s),
     scores as (select p.other as id, max(p.shared / (s.mean * least(s.words, c.token_count))) as score
                  from pairs p join sizes s using (mine) join chunks c on c.id = p.other join documents d on d.id = c.document_id
                 where d.id <> %(document)s and d.wiki_at is not null group by p.other)
select c.document_id, d.title, c.position, c.heading, c.content
  from scores s join chunks c on c.id = s.id join documents d on d.id = c.document_id
 where s.score >= %(least)s order by s.score desc, s.id limit %(limit)s
"""


async def by_words(db: Db, sql: str, query: str, limit: int, covering: float = 0) -> list[Any]:
    """질문과 낱말이 많이 겹치는 것부터 id를 돌려준다. `covering`은 질문의 낱말이 얼마나 나와야 하는지(드문 낱말일수록 무겁게, 0~1)."""
    words = await asyncio.to_thread(terms, query)
    rows = await db.rows(sql, {"terms": words, "k1": K1, "b": B, "limit": limit}) if words else []
    return [r["id"] for r in rows if r["covered"] >= covering]
