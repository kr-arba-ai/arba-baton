"""위키 글의 근거 번호와 링크 검사. 모델 없이 글자만 본다."""

from __future__ import annotations

import pytest

from baton.domain import wiki
from baton.domain.wiki import PagePlan


@pytest.mark.parametrize(
    ("body", "numbers"),
    [
        ("반납은 7일 안에 한다 [3].", [3]),
        ("두 곳에 적혀 있다 [2, 1].", [2, 1]),
        ("나란히 적은 것 [2][5] 도 센다", [2, 5]),
        ("이어서 적은 것 [2-4] 은 푼다", [2, 3, 4]),
        ("각주처럼 [^7] 적기도 한다", [7]),
        ("[1](https://example.com) 은 링크다", []),
        ("`rows[1]` 과\n```py\nx[2]\n```\n는 코드다", []),
        ("items[0] 은 순서다", []),
        ("[[3]] 은 링크 모양이다", []),
    ],
)
def test_근거_번호를_찾는다(body: str, numbers: list[int]) -> None:
    assert wiki.cited(body) == numbers


def test_나온_차례대로_다시_매기고_모르는_번호는_뺀다() -> None:
    body = "가 [7, 9]. 나 [3][7]. 다 [42]. `[7]`"
    assert wiki.renumber(body, {3, 7}) == ("가 [1]. 나 [2][1]. 다. `[7]`", [7, 3])


def test_링크를_찾고_없는_글로_가는_것은_글자로_바꾼다() -> None:
    body = "[[대출 규정]]과 [[예약|미리 맡아 두기]], [[없는 글]], [[없는 글|다른 말]]"
    assert wiki.linked(body) == ["대출 규정", "예약", "없는 글"]
    assert wiki.repair(body, set(), ["대출  규정", "예약"]) == "[[대출 규정]]과 [[예약|미리 맡아 두기]], 없는 글, 다른 말"


def test_사소한_실수는_묻지_않고_고친다() -> None:
    body = "# 대출 규정\n\n# 기간\n\n7일이다 [[2]]. [[예약]]을 본다\n\n##연장\n\n```sh\n# 주석\n```"
    assert wiki.tidy(body, "대출 규정", ["예약"]) == "## 기간\n\n7일이다 [2]. [[예약]]을 본다\n\n## 연장\n\n```sh\n# 주석\n```"


def test_고칠_점을_알려_준다() -> None:
    long = "이 문단은 어디에서 온 말인지 알 수 없는데도 아주 길게 이어지면서 사실처럼 단정하고 있다. 그래서 돌려보낸다."
    body = f"## 기간\n\n빌린 날부터 7일이다 [1][9]. [[없는 글]] 참고.\n\n{long}\n\n짧은 말."
    problems = wiki.check_page(body, {1, 2}, ["대출 규정"], kept=[1, 2])
    assert len(problems) == 4
    assert "[9]" in problems[0]
    assert "[[없는 글]]" in problems[1]
    assert "[2]" in problems[2] and "[1]" not in problems[2]
    assert "이 문단은" in problems[3]


def test_번호가_달린_문단에_딸린_표와_목록은_봐준다() -> None:
    rows = "| 물건 | 기간 |\n|---|---|\n| 노트북과 충전기와 가방 한 벌 | 빌린 날부터 이레 동안 |\n| 카메라와 삼각대와 조명 한 벌 | 빌린 날부터 사흘 동안 |"
    assert wiki.check_page(f"빌리는 기간은 물건마다 다르다 [1].\n\n{rows}", {1}, []) == []
    assert wiki.check_page(rows, {1}, []) != []
    assert wiki.check_page("", {1}, []) == ["본문이 비어 있다"]


def test_읽은_글에_없는_다른_나라_말과_조각이라는_말을_돌려보낸다() -> None:
    body = "장애 등급은 сервис에서 생긴 문제의 정도를 나눈 기준이다 [1].\n\n누가 정하는지는 받은 조각에 없다 [1]."
    problems = wiki.check_page(body, {1}, [], read="등급은 셋으로 나눈다")
    assert len(problems) == 2
    assert "“сервис”" in problems[0]
    assert "‘조각’" in problems[1]
    assert wiki.check_page(body, {1}, [], read="조각을 모은다. сеть") == []
    assert wiki.check_page("会社の規則です [1]。", {1}, []) == [], "일부러 그 나라 말로 쓴 글이다"


def test_없는_것을_없다고_적으면_돌려보낸다() -> None:
    body = "사후 정리는 이틀 안에 한다 [1].\n\n## 모르는 것\n\n누가 하는지는 이 문서에 적혀 있지 않다 [1]."
    assert len(wiki.check_page(body, {1}, [], read="사후 정리는 이틀 안에 한다")) == 1
    assert wiki.check_page(body, {1}, [], read="담당자가 적혀 있지 않으면 팀장이 한다") == [], "문서가 한 말이다"


def test_우리말에_섞인_영어도_돌려보낸다() -> None:
    body = "who가 정하는지를 적은 글이다 [1]. main을 고치고 API를 부른다 [1]. `git log를` 본다 [1]."
    problems = wiki.check_page(body, {1}, [], read="Main 브랜치", summary="절차를 introduce한다")
    assert len(problems) == 1
    assert "“introduce”, “who”은" in problems[0]


def _page(title: str, passages: list[int], kind: wiki.Kind = "concept", about: str = "설명") -> PagePlan:
    return PagePlan(title=title, kind=kind, about=about, passages=passages)


def test_쓸_글을_다듬는다() -> None:
    plan = [
        _page("반납", [2, 99]),
        _page("[반납]", [3]),  # 같은 글
        _page("대여", [1]),  # 이미 있는 글의 다른 이름
        _page("근거 없는 글", [77]),
        _page("엉뚱한 제목", [1], kind="summary", about="무엇을 다루는지"),
    ]
    names = {"빌리기": "빌리기", "대여": "빌리기"}
    got = wiki.arrange_pages(plan, document="규정.md", summary="규정 요약", passages={1, 2, 3, 4, 5, 6}, names=names)
    assert [(p.title, p.kind, p.passages) for p in got] == [
        ("규정 요약", "summary", [1, 2, 3, 4, 5, 6]),
        ("빌리기", "concept", [1]),  # 이미 있는 글이 새 글보다 앞이다
        ("반납", "concept", [2, 3]),
    ]
    assert got[0].about == "무엇을 다루는지"


def test_짧은_문서는_잘게_쪼개지_않는다() -> None:
    plan = [_page(f"글 {i}", [1]) for i in range(20)]
    short = wiki.arrange_pages(plan, document="메모", summary="메모 요약", passages={1}, names={})
    long = wiki.arrange_pages(plan, document="책", summary="책 요약", passages=set(range(1, 60)), names={})
    assert (len(short), len(long)) == (2, wiki.MAX_PAGES)


def test_고칠_글은_새_글에_밀리지_않는다() -> None:
    plan = [_page(f"글 {i}", [1]) for i in range(20)]
    names = {f"글 {i}": f"글 {i}" for i in (17, 18, 19)}
    got = wiki.arrange_pages(plan, document="메모", summary="메모 요약", passages={1}, names=names)
    assert [p.title for p in got] == ["메모 요약", "글 17", "글 18", "글 19", "글 0"]


def test_긴_문서는_나눠_읽는다() -> None:
    chunks = [{"content": "가" * 400}, {"content": "나" * 700}, {"content": "다" * 100}, {"content": "라" * 5000}]
    assert [[len(c["content"]) for c in part] for part in wiki.parts(chunks, size=1000)] == [[400], [700, 100], [5000]]
    assert wiki.parts([]) == []


@pytest.mark.parametrize(
    ("document", "title"),
    [("대출 규정.md", "대출 규정 요약"), ("회의 요약.txt", "회의 요약"), ("v1.2 [초안]", "v1.2 초안 요약"), (".md", "문서 요약")],
)
def test_요약_글의_제목(document: str, title: str) -> None:
    assert wiki.summary_title(document) == title
