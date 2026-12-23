"""위키 글의 모양과, 저장하기 전에 코드로 하는 검사.

글은 모델이 쓰지만 근거 번호와 글끼리 잇는 링크가 맞는지는 코드가 본다. 모델이 지어낸 번호나 없는 글로 가는 링크가 쌓이면
나중에 위키의 무엇을 믿어야 할지 알 수 없다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any, Literal

from pydantic import Field

from baton.domain.plan import Strict

Kind = Literal["summary", "concept", "entity", "howto"]

KINDS = {"summary": "문서 요약", "concept": "개념", "entity": "대상", "howto": "방법", "answer": "물음과 답"}

PART = 24_000  # 한 번에 읽을 글자 수. 이보다 긴 문서는 나눠 읽는다
MAX_PAGES = 8  # 한 번 읽고 쓰거나 고칠 글의 수
TITLE = 80

_CODE = re.compile(r"(^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$|`[^`\n]+`)", re.M | re.S)
_CITE = re.compile(r"([ \t]*)(?<!\[)\[\^?([1-9]\d{0,2}(?:\s*[,\-–~]\s*\^?[1-9]\d{0,2})*)\](?![(\]])")
_LINK = re.compile(r"\[\[([^\[\]|\n]+?)(?:\|([^\[\]\n]+?))?\]\]")


class PagePlan(Strict):
    """쓰거나 고칠 글 하나."""

    title: str = Field(description="글의 제목. 이미 있는 글을 고칠 때는 그 제목을 그대로 적는다")
    kind: Kind = Field(description="summary는 문서 요약, concept은 개념이나 용어, entity는 사람·조직·제품·시스템, howto는 방법이나 절차")
    about: str = Field(description="이 글에 담을 내용을 한두 문장으로")
    passages: list[int] = Field(description="이 글의 근거가 될 조각의 번호")


class WikiPlan(Strict):
    """문서 한 부분을 읽고 쓰거나 고칠 글들."""

    pages: list[PagePlan]


class WikiPage(Strict):
    """글 하나의 새 내용."""

    summary: str = Field(description="목록에서 볼 한 줄 요약. 근거 번호 없이 한 문장")
    aliases: list[str] = Field(description="같은 것을 부르는 다른 이름. 파일 이름은 적지 않는다. 없으면 빈 목록")
    body: str = Field(description="본문(마크다운). 글의 제목은 다시 적지 않는다")


def key(title: str) -> str:
    """제목을 견줄 때 쓰는 모양. 대소문자와 빈칸의 차이는 같은 제목으로 본다."""
    return re.sub(r"\s+", " ", title).strip().lower()


def clean_title(title: str) -> str:
    """링크 문법을 깨는 글자를 뺀 제목."""
    return re.sub(r"\s+", " ", re.sub(r"[\[\]|#`]", " ", title)).strip()[:TITLE].strip()


def summary_title(document: str) -> str:
    """문서 요약 글의 제목. 문서 이름에서 확장자를 뺀다."""
    name = clean_title(re.sub(r"\.[A-Za-z0-9]{1,8}$", "", document.strip())) or "문서"
    return name if name.endswith("요약") else f"{name[: TITLE - 3].strip()} 요약"


# 근거 번호와 링크 ------------------------------------------------


def _outside_code(text: str, change: Callable[[str], str]) -> str:
    """코드는 그대로 두고 나머지 글에만 적용한다."""
    return "".join(part if i % 2 else change(part) for i, part in enumerate(_CODE.split(text)))


def _prose(text: str) -> str:
    return "".join(" " if i % 2 else part for i, part in enumerate(_CODE.split(text)))


def _numbers(inside: str) -> list[int]:
    """`1, 3`이나 `2-4`처럼 적은 것을 번호들로 푼다."""
    found: list[int] = []
    for part in inside.split(","):
        ends = [int(n) for n in re.findall(r"\d+", part)]
        found += range(ends[0], ends[1] + 1) if len(ends) == 2 and ends[0] < ends[1] <= ends[0] + 20 else ends
    return found


def cited(body: str) -> list[int]:
    """본문에 달린 근거 번호. 처음 나온 차례대로."""
    return list(dict.fromkeys(n for m in _CITE.finditer(_prose(body)) for n in _numbers(m[2])))


def linked(body: str) -> list[str]:
    """본문이 `[[제목]]`으로 가리키는 글들의 제목."""
    return list(dict.fromkeys(m[1].strip() for m in _LINK.finditer(_prose(body))))


def cite(body: str, change: Callable[[int], Iterable[int]]) -> str:
    """근거 번호를 `change`가 돌려주는 번호들로 바꾼다. 남는 번호가 없으면 괄호째 뺀다."""

    def swap(match: re.Match[str]) -> str:
        numbers = sorted({new for old in _numbers(match[2]) for new in change(old)})
        return f"{match[1]}[{', '.join(map(str, numbers))}]" if numbers else ""

    return _outside_code(body, lambda text: _CITE.sub(swap, text))


def relink(body: str, name: Callable[[str], str | None]) -> str:
    """링크가 가리키는 이름을 바꾼다. 보이는 글자는 그대로 둔다."""

    def swap(match: re.Match[str]) -> str:
        title = match[1].strip()
        new = name(title)
        return f"[[{new}|{(match[2] or title).strip()}]]" if new and new != title else match[0]

    return _outside_code(body, lambda text: _LINK.sub(swap, text))


def renumber(body: str, known: Collection[int]) -> tuple[str, list[int]]:
    """처음 나온 차례대로 1번부터 다시 매긴다. 받지 않은 번호는 뺀다. 둘째 값의 i번째가 새 번호 i+1의 옛 번호다."""
    order = [n for n in cited(body) if n in known]
    new = {old: i for i, old in enumerate(order, 1)}
    return cite(body, lambda n: [new[n]] if n in new else []), order


def tidy(body: str, title: str, titles: Collection[str]) -> str:
    """모델이 흔히 하는 사소한 실수를 물어보지 않고 고친다."""
    body = body.strip()
    first, _, rest = body.partition("\n")
    if first.startswith("# ") and key(first.lstrip("# ")) == key(title):
        body = rest.strip()  # 제목은 화면이 따로 보여 준다
    names = {key(t) for t in titles}

    def number(match: re.Match[str]) -> str:
        """근거 번호를 링크처럼 `[[3]]`으로 적은 것."""
        return f"[{match[1]}]" if re.fullmatch(r"[\d\s,]+", match[1]) and key(match[1]) not in names else match[0]

    def heading(text: str) -> str:
        text = re.sub(r"^(#{2,6})(?=[^\s#])", r"\1 ", text, flags=re.M)  # `##제목`처럼 붙여 쓴 것
        return re.sub(r"^#(?= \S)", "##", text, flags=re.M)

    return _outside_code(body, lambda text: _LINK.sub(number, heading(text)))


# 검사 -----------------------------------------------------------

_HEADING = re.compile(r"^\s*#{1,6}\s.*$", re.M)
_LISTED = re.compile(r"(?:\||[-*+] |\d+\. )")
_FOREIGN = [  # 키릴, 히브리, 아랍, 데바나가리, 타이, 가나, 한자
    re.compile(f"[{letters}]+")
    for letters in ("\u0400-\u04ff", "\u0590-\u05ff", "\u0600-\u06ff", "\u0900-\u097f", "\u0e00-\u0e7f", "\u3040-\u30ff", "\u3400-\u9fff")
]

_MIXED = re.compile(r"(?<![A-Za-z])[a-z]{3,}(?=[가-힣])")  # `who가`처럼 우리말에 섞어 쓴 영어 낱말
_ABSENT = re.compile(r"(?:적혀|나와|쓰여) ?있지 않|확인할 수 없")


def check_page(
    body: str, known: Collection[int], titles: Collection[str], kept: Collection[int] = (), *, read: str = "", summary: str = ""
) -> list[str]:
    """모델에게 그대로 돌려보낼 고칠 점들. `kept`는 앞 판에서 쓰던, 아직 있는 근거이고 `read`는 모델이 읽은 글이다."""
    if not body.strip():
        return ["본문이 비어 있다"]
    problems = []
    used = cited(body)
    if unknown := [n for n in used if n not in known]:
        problems.append(f"근거 번호 {_listed(unknown)}은 받은 조각에 없다. 받은 번호만 쓰고, 근거가 없는 말이면 뺀다")
    names = {key(t) for t in titles}
    if missing := [t for t in linked(body) if key(t) not in names]:
        problems.append(f"{', '.join(f'[[{t}]]' for t in missing)}은 없는 글이다. 목록에 있는 제목을 그대로 적거나 괄호를 뺀다")
    if lost := [n for n in kept if n not in used]:
        problems.append(f"앞 판에 있던 근거 {_listed(lost)}이 사라졌다. 그 근거로 쓴 내용을 되살린다")
    if bare := _uncited(body):
        problems.append("근거 번호가 없는 문단이 있다. 받은 조각에 근거가 있으면 번호를 달고 없으면 뺀다: " + " / ".join(bare[:4]))
    if odd := _slips(f"{summary}\n\n{body}", read):
        problems.append(f"{', '.join(f'“{word}”' for word in odd[:4])}은 받은 글에 없는 다른 나라 말이다. 이 글의 말로 바꾼다")
    if "조각" in _prose(body) and "조각" not in read:
        problems.append("읽는 사람은 조각이 무엇인지 모른다. ‘조각’이 들어간 문장은 빼거나, 그 말 없이 다시 적는다")
    if (absent := _ABSENT.search(_prose(body))) and absent[0] not in read:  # 다른 문서를 더하면 틀린 말이 된다
        problems.append(f"문서에 없는 것을 없다고 적었다(“{absent[0]}”). 그 문장과, 그 말만 담은 소제목을 뺀다")
    return problems


def repair(body: str, known: Collection[int], titles: Collection[str]) -> str:
    """다시 시켜도 남은 잘못을 코드로 고친다. 받지 않은 번호는 빼고, 없는 글로 가는 링크는 그냥 글자로 만든다."""
    names = {key(t) for t in titles}
    plain = _outside_code(body, lambda text: _LINK.sub(lambda m: m[0] if key(m[1]) in names else (m[2] or m[1]).strip(), text))
    return cite(plain, lambda n: [n] if n in known else []).strip()


def _listed(numbers: Iterable[int]) -> str:
    return ", ".join(f"[{n}]" for n in numbers)


def _slips(body: str, read: str) -> list[str]:
    """읽은 글에는 없는 다른 나라 낱말. 작은 모델이 가끔 섞어 쓴다. 그 나라 글자가 많으면 일부러 그 말로 쓴 글이다."""
    text = _prose(body)
    found = [word for letters in _FOREIGN if not letters.search(read) for word in letters.findall(text)]
    if len("".join(found)) * 10 >= len(text):
        found = []
    english = [word for word in _MIXED.findall(text) if word not in read.lower()]
    return list(dict.fromkeys([*found, *english]))


def _uncited(body: str) -> list[str]:
    """근거 번호 없이 길게 말한 문단들의 첫머리. 바로 앞뒤 문단에 번호가 있는 표와 목록은 봐준다."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", _CODE.sub("", body)) if b.strip()]
    found = []
    for i, block in enumerate(blocks):
        text = _HEADING.sub("", block).strip()
        if cited(text) or len(re.sub(r"\W+", "", _LINK.sub("", text))) < 40:
            continue
        if _LISTED.match(text) and any(cited(near) for near in blocks[max(0, i - 1) : i + 2]):
            continue
        found.append(f"“{' '.join(text.split())[:40]}…”")
    return found


# 계획 다듬기 -------------------------------------------------------


def room(passages: int) -> int:
    """읽은 양에 견줘 새로 쓸 만한 글의 수. 짧은 문서를 잘게 쪼개지 않게 한다."""
    return min(MAX_PAGES, 2 + passages // 3)


def arrange_pages(
    pages: Sequence[PagePlan], *, document: str, summary: str, passages: Collection[int], names: Mapping[str, str]
) -> list[PagePlan]:
    """쓸 수 있게 다듬은 글 목록. 문서 요약 글은 빠졌어도 넣어 맨 앞에 두고, 이미 있는 글을 고치는 것이 그다음이다.

    새 글의 수만 읽은 양에 견줘 줄인다. 고칠 글까지 함께 세면, 새 글에 밀려 같은 주제가 문서마다 흩어진다.
    `summary`는 이 문서의 요약 글 제목이고, `names`는 이미 있는 글의 제목과 다른 이름(`key`)에서 제목을 찾는 표다.
    """
    every = sorted(passages)
    head = PagePlan(title=summary, kind="summary", about=f"{document}에 무엇이 적혀 있는지", passages=every)
    found: dict[str, PagePlan] = {}
    for page in pages:
        title = clean_title(page.title)
        title = names.get(key(title), title)
        known = sorted({n for n in page.passages if n in passages})
        if page.kind == "summary" or key(title) == key(summary):
            if key(title) == key(summary) or key(title) not in names:  # 다른 문서의 요약은 건드리지 않는다
                head = head.model_copy(update={"about": page.about or head.about})
            continue
        if not title or not known:
            continue
        if same := found.get(key(title)):
            merged = {"about": f"{same.about} {page.about}".strip(), "passages": sorted({*same.passages, *known})}
            found[key(title)] = same.model_copy(update=merged)
        else:
            found[key(title)] = page.model_copy(update={"title": title, "passages": known})
    known_pages = [page for name, page in found.items() if name in names]
    new_pages = [page for name, page in found.items() if name not in names]
    return [head, *known_pages, *new_pages[: room(len(passages)) - 1]][:MAX_PAGES]


def parts(chunks: Sequence[Mapping[str, Any]], size: int = PART) -> list[list[Mapping[str, Any]]]:
    """문서의 조각들을 한 번에 읽을 만큼씩 묶는다. 같은 문서면 언제 불러도 같게 나뉜다."""
    found: list[list[Mapping[str, Any]]] = []
    room_left = 0
    for chunk in chunks:
        length = len(chunk["content"])
        if not found or length > room_left:
            found.append([])
            room_left = size
        found[-1].append(chunk)
        room_left -= length
    return found
