"""질문 하나에 답하는 동안 꺼내 본 문서 조각들.

처음 찾은 것이든 답하다가 더 찾은 것이든, 같은 조각은 언제나 같은 번호를 쓴다. 그래야 답에 달린 `[3]`이 무엇인지 알 수 있다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from baton.domain.wiki import cite, cited
from baton.guard.quote import quoted

FIELDS = ("document_id", "position", "title", "heading", "content")


class Shelf:
    def __init__(self, rows: Iterable[Mapping[str, Any]] = ()):
        self.rows: list[dict[str, Any]] = []
        for row in rows:
            self.put(row)

    def put(self, row: Mapping[str, Any]) -> int:
        """조각의 번호. 처음 보는 것이면 다음 번호를 준다."""
        fresh = {name: row[name] for name in FIELDS}
        for n, old in enumerate(self.rows, 1):
            if old["content"] == fresh["content"] and old["title"] == fresh["title"]:
                return n
        self.rows.append(fresh)
        return len(self.rows)

    def passage(self, row: Mapping[str, Any]) -> str:
        """모델에게 보여 줄 조각."""
        return quoted("passage", row["content"], n=str(self.put(row)), document=row["title"], section=row["heading"])

    def page(self, page: Mapping[str, Any], limit: int = 8_000) -> str:
        """모델에게 보여 줄 위키 글. 글에 달린 번호를 이 책장의 번호로 바꾼다. 그래서 답은 언제나 원래 문서를 근거로 단다."""
        body, sources = page["body"], {s["n"]: s for s in page["sources"]}
        if len(body) > limit:
            body = f"{body[:limit].rsplit('\n', 1)[0]}\n… (뒤를 줄였다)"
        numbers = {n: self.put(sources[n]) for n in cited(body) if n in sources}
        return quoted("wiki", cite(body, lambda n: [numbers[n]] if n in numbers else []), title=page["title"])
