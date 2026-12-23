"""문서를 조각으로 나누고 한국어를 낱말로 쪼갠다."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from functools import lru_cache

from kiwipiepy import Kiwi  # type: ignore[import-untyped]
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

CHUNK_SIZE, CHUNK_OVERLAP = 900, 120

# 검색에 도움이 되는 품사: 명사, 동사와 형용사의 줄기, 어근, 외국어, 한자, 숫자
_TAGS = ("NN", "NR", "VV", "VA", "XR", "SL", "SH", "SN")
_STOP = {"하", "되", "있", "없", "이", "것", "수", "등", "때", "및", "the", "a", "an", "of", "to", "in", "is", "and", "or"}
_lock = threading.Lock()


@dataclass(frozen=True)
class Piece:
    heading: str
    content: str


@lru_cache(maxsize=1)
def _kiwi() -> Kiwi:
    return Kiwi()


def terms(text: str) -> list[str]:
    """검색용 낱말. `검색했습니다`와 `검색하는`이 같은 낱말이 되도록 조사와 어미를 뺀다."""
    with _lock:
        tokens = _kiwi().tokenize(text)
    found = (t.form.lower() for t in tokens if t.tag.startswith(_TAGS))
    return [w for w in found if w not in _STOP and len(w) <= 60]


def split(text: str, *, markdown: bool) -> list[Piece]:
    """제목 단위로 먼저 나누고, 긴 것은 문단·문장 경계에서 다시 나눈다."""
    cutter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP, separators=["\n\n", "\n", ". ", "。", " ", ""]
    )
    if not markdown:
        return [Piece("", c.strip()) for c in cutter.split_text(text) if c.strip()]
    levels = [("#" * n, str(n)) for n in range(1, 5)]
    pieces = []
    for part in MarkdownHeaderTextSplitter(levels, strip_headers=True).split_text(text):
        heading = " > ".join(part.metadata[k] for _, k in levels if k in part.metadata)
        pieces += [Piece(heading, c.strip()) for c in cutter.split_text(part.page_content) if c.strip()]
    return pieces
