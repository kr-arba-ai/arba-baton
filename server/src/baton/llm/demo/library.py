"""데모 모델의 사서 대사. 받은 문서 조각을 그대로 옮겨 위키 글과 답을 만든다.

지어낸 대사가 아니라 등록한 문서의 글이므로, 어떤 문서를 등록해도 근거 번호와 링크가 실제로 맞는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import unescape

_PASSAGE = re.compile(r"<passage n=(\"\d+\")((?: \w+=(?:\"[^\"]*\"|'[^']*'))*)>\n(.*?)\n</passage>", re.S)


@dataclass(frozen=True)
class Passage:
    n: int
    document: str
    section: str
    text: str


def passages(text: str) -> list[Passage]:
    found = []
    for n, about, body in _PASSAGE.findall(text):
        named = {k: unescape(v[1:-1], {"&quot;": '"'}) for k, v in re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*')", about)}
        found.append(Passage(int(n.strip('"')), named.get("document", ""), named.get("section", ""), body))
    return found


def between(text: str, tag: str) -> str:
    found = re.search(rf"<{tag}\b[^>]*>\n(.*?)\n</{tag}>", text, re.S)
    return found.group(1) if found else ""


def plan(request: str) -> dict[str, Any]:
    """소제목마다 글 하나."""
    document = between(request, "document")
    summary, limit = re.search(r"제목은 `(.+?)`다", request), re.search(r"모두 (\d+)개를", request)
    title = summary.group(1) if summary else "문서 요약"
    found = passages(document)
    pages = [{"title": title, "kind": "summary", "about": "문서가 다루는 내용", "passages": [p.n for p in found]}]
    topics: dict[str, list[int]] = {}
    for p in found:
        topics.setdefault(p.section.split(" > ")[-1] or title.removesuffix(" 요약"), []).append(p.n)
    for topic, numbers in list(topics.items())[: int(limit.group(1)) - 1 if limit else 4]:
        kind = "howto" if re.search(r"방법|순서|절차|하기|준비", topic) else "concept"
        pages.append({"title": topic, "kind": kind, "about": f"{topic}에 관한 내용", "passages": numbers})
    return {"pages": pages}


def page(request: str) -> dict[str, Any]:
    """받은 조각을 근거 번호와 함께 옮겨 적는다. 이미 있는 글이면 그 뒤에 더한다."""
    given, now = passages(between(request, "passages")), between(request, "page")
    links = re.findall(r"^- (.+)$", between(request, "titles"), re.M)
    if "(문서 요약)" in request.rsplit("제목: ", 1)[-1].split("\n")[0]:
        body = f"{_first(given[0].text)} [{given[0].n}]" if given else ""
        if links:
            body += "\n\n## 함께 볼 글\n\n" + "\n".join(f"- [[{title}]]" for title in links[:6])
    else:
        used = {int(n) for n in re.findall(r"\[(\d+)\]", now)}
        body = "\n\n".join([now, *(_cited(p) for p in given if p.n not in used)]).strip()
    return {"summary": _first(given[0].text) if given else "", "aliases": [], "body": body}


def reply(request: str) -> str:
    """먼저 찾은 조각에서 답이 될 만한 줄을 옮긴다."""
    question, found = between(request, "question"), passages(between(request, "found"))
    if not found:
        return "등록한 문서에서 관련된 내용을 찾지 못했습니다. 이 내용이 담긴 문서를 등록하면 답할 수 있습니다."
    words = set(re.findall(r"\w{2,}", question))
    best = max(found, key=lambda p: sum(w[:2] in f"{p.section} {p.text}" for w in words))
    where = f"**{best.document}**" + (f"의 ‘{best.section.split(' > ')[-1]}’" if best.section else "")
    return f"{where}에 이렇게 적혀 있습니다.\n\n{_cited(best)}\n\n데모 모델은 찾은 부분을 그대로 보여 줍니다. 진짜 모델을 고르면 읽고 정리해 답합니다."


def _first(text: str) -> str:
    """첫 문장."""
    line = next((s for raw in text.splitlines() if (s := re.sub(r"^\s*(?:[-*]|\d+\.)\s+|\*\*", "", raw).strip())), "")
    return re.split(r"(?<=[.!?])\s", line, maxsplit=1)[0]


def _cited(passage: Passage) -> str:
    """조각의 글 끝에 번호를 단다. 코드로 끝나면 다음 줄에 단다."""
    text = passage.text.strip()
    return f"{text}\n\n출처 [{passage.n}]" if text.endswith("```") else f"{text} [{passage.n}]"
