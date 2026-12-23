"""뜻으로 찾기(pgvector). 임베딩 모델 대신 낱말 몇 개의 뜻만 아는 가짜를 쓴다."""

from __future__ import annotations

import pytest
from langchain_core.embeddings import Embeddings

from baton.config import Settings
from baton.container import open_container
from baton.knowledge.service import Knowledge

RULES = """# 연차

연차는 사흘 전에 신청한다.

# 배포

배포는 화요일에 한다.
"""


class Senses(Embeddings):
    """뜻이 같은 낱말을 같은 쪽에 놓는다."""

    WORDS = (("연차", "휴가", "쉬"), ("배포", "릴리스"), ("택배", "소포"))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return [0.1 + sum(text.count(word) for word in words) for words in self.WORDS]


async def test_finds_the_same_meaning_in_other_words(settings: Settings) -> None:
    async with open_container(settings) as c:
        if not c.db.vector_schema:
            pytest.skip("시험용 PostgreSQL에 pgvector가 없다")
        plain = Knowledge(c.db)
        await plain.add("규정.md", RULES.encode(), "text/markdown")
        question = "언제까지 말하고 쉬면 돼?"
        assert await plain.search(question) == [], "겹치는 낱말이 없다"

        meaning = Knowledge(c.db, Senses(), "fake:one")
        assert await meaning.embed_missing() == 2, "임베딩을 켜기 전에 등록한 문서"
        assert await meaning.embed_missing() == 0
        assert (await meaning.search(question, 1))[0].page_content == "연차는 사흘 전에 신청한다."
        await meaning.add("우편.md", "소포는 안내 데스크에 맡긴다.".encode(), "text/markdown")
        assert (await meaning.search("택배 찾는 곳", 1))[0].metadata["title"] == "우편.md", "새 문서는 등록할 때 함께 만든다"
        assert (await meaning.search("화요일 배포", 1))[0].page_content == "배포는 화요일에 한다.", "낱말과 뜻의 순위를 합친다"
        assert await Knowledge(c.db, Senses(), "fake:two").embed_missing() == 3, "모델을 바꾸면 모두 다시 만든다"
