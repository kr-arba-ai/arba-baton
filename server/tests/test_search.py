"""뜻으로 찾기(pgvector). 임베딩 모델 대신 낱말 몇 개의 뜻만 아는 가짜를 쓴다."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import httpx
import pytest
from langchain_core.embeddings import Embeddings

from baton.config import Settings
from baton.container import open_container
from baton.knowledge.service import Knowledge
from baton.llm import bge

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
        assert await meaning.embedded() == (2, 3), "등록은 임베딩을 기다리지 않는다"
        assert await meaning.embed_missing() == 1
        assert (await meaning.search("택배 찾는 곳", 1))[0].metadata["title"] == "우편.md"
        assert (await meaning.search("화요일 배포", 1))[0].page_content == "배포는 화요일에 한다.", "낱말과 뜻의 순위를 합친다"
        assert await Knowledge(c.db, Senses(), "fake:two").embed_missing() == 3, "모델을 바꾸면 모두 다시 만든다"


class Broken(Senses):
    def embed_query(self, text: str) -> list[float]:
        raise RuntimeError("모델이 답하지 않는다")


async def test_far_passages_and_a_silent_model(settings: Settings) -> None:
    async with open_container(settings) as c:
        if not c.db.vector_schema:
            pytest.skip("시험용 PostgreSQL에 pgvector가 없다")
        senses = Senses()
        senses.floor = 0.9  # type: ignore[attr-defined]
        knowledge = Knowledge(c.db, senses, "fake:one")
        await knowledge.add("규정.md", RULES.encode(), "text/markdown")
        await knowledge.embed_missing()
        assert await knowledge.search("소포") == [], "뜻이 먼 것은 가장 가까워도 버린다"
        broken = Knowledge(c.db, Broken(), "fake:one")
        assert (await broken.search("연차 신청"))[0].page_content == "연차는 사흘 전에 신청한다.", "낱말로는 찾는다"
        await broken.add("새 글.md", "주차는 지하에 한다.".encode(), "text/markdown")
        filling = asyncio.create_task(broken.keep_embedding())
        while not broken.embedding_error:
            await asyncio.sleep(0.01)
        filling.cancel()
        assert (await broken.search("주차"))[0].metadata["title"] == "새 글.md"


async def test_new_documents_are_filled_in_the_background(settings: Settings) -> None:
    async with open_container(settings) as c:
        if not c.db.vector_schema:
            pytest.skip("시험용 PostgreSQL에 pgvector가 없다")
        knowledge = Knowledge(c.db, Senses(), "fake:one")
        filling = asyncio.create_task(knowledge.keep_embedding())
        await asyncio.sleep(0.1)
        await knowledge.add("규정.md", RULES.encode(), "text/markdown")
        async with asyncio.timeout(5):
            while await knowledge.embedded() != (2, 2):
                await asyncio.sleep(0.01)
        filling.cancel()


def test_only_the_expected_file_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given = {"a.json": b"good", "b.onnx": b"changed"}
    monkeypatch.setattr(bge, "FILES", {name: (name, 4, hashlib.sha256(b"good").hexdigest()) for name in given})
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=given[r.url.path.rsplit("/", 1)[1]])))
    monkeypatch.setattr(bge.httpx, "stream", client.stream)
    model = bge.BgeM3(tmp_path)
    with pytest.raises(bge.DownloadError, match=r"b\.onnx"):
        model._download()
    assert [f.name for f in tmp_path.iterdir()] == ["a.json"] and not model.downloaded


def test_real_model() -> None:
    model = bge.BgeM3(Settings().data_dir / "models" / "bge-m3")
    if not model.downloaded:
        pytest.skip("bge-m3를 받아 두지 않았다")
    ask, near, far = model.embed_documents(
        ["새벽에 호출을 받으면 언제까지 응답해?", "알림이 오면 15분 안에 확인했다고 답한다.", "토큰은 90일마다 바꾼다."]
    )
    dot = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert len(ask) == 1024 and dot(ask, near) > max(dot(ask, far), model.floor)
