"""지식: 등록한 문서를 위키로 정리하고 문서에 묻는다. 진짜 PostgreSQL에 저장하고 모델만 각본대로 답한다."""

from __future__ import annotations

import asyncio
import io
import zipfile
from typing import Any

import pytest
from langchain_core.exceptions import ModelAuthenticationError, ModelRefusalError
from langchain_core.messages import AIMessage, HumanMessage

from baton.config import Settings
from baton.container import Container, open_container
from baton.domain.policy import RunOptions
from baton.domain.wiki import cited, linked
from baton.knowledge.wiki import WikiError
from baton.runtime.manager import Busy, NotFound
from tests.fakes import Call, lead, step, use
from tests.test_manager import app, status

DEPLOY = """# 배포

배포는 매주 화요일 오전 10시에 한다.

## 준비

배포 하루 전에 DB를 백업한다. 백업 파일은 30일 동안 보관한다.

## 되돌리기

문제가 생기면 이전 판을 다시 배포한다. 되돌리는 결정은 당번이 한다.

## 알림

배포가 끝나면 메신저로 알린다.

## 휴일

휴일이 끼면 다음 날로 미룬다.

## 기록

바뀐 내용은 배포 기록에 적는다.
"""
DUTY = """# 당번

당번은 한 주씩 돌아가며 맡는다. 당번은 배포를 지켜보고 문제가 생기면 되돌리기를 결정한다.
"""


async def add(c: Container, title: str, text: str) -> str:
    document_id, created = await c.services.knowledge.add(title, text.encode(), "text/markdown")
    assert created
    return document_id


async def build(c: Container, ids: list[str] | None = None) -> str:
    run_id = await c.librarian.build(ids)
    await c.manager.wait(run_id)
    return run_id


async def pages(c: Container) -> dict[str, dict[str, Any]]:
    found = [await c.services.wiki.page(p["id"]) for p in await c.services.wiki.pages()]
    return {p["title"]: p for p in found if p}


def plan(*topics: tuple[str, list[int]], kind: str = "concept") -> dict[str, Any]:
    return {"pages": [{"title": t, "kind": kind, "about": f"{t}의 내용", "passages": n} for t, n in topics]}


def page(body: str, summary: str = "요약", aliases: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"summary": summary, "aliases": list(aliases), "body": body}


def asked_for(call: Call) -> str:
    """지금 써 달라고 한 글의 제목."""
    first = next(m.text for m in call.messages if isinstance(m, HumanMessage))
    return first.split("위키에 실을 글을 써라.\n\n제목: ")[-1].rsplit("담을 내용: ", 1)[0].rsplit(" (", 1)[0]


# 정리 ------------------------------------------------------------


async def test_documents_become_linked_pages(settings: Settings) -> None:
    settings.demo_delay = 0
    async with open_container(settings) as c:
        first, second = await add(c, "배포 순서.md", DEPLOY), await add(c, "당번.md", DUTY)
        run_id = await build(c)
        detail = await c.runs.detail(run_id)
        assert detail and detail["run"]["status"] == "done", detail and detail["run"]["error"]
        assert detail["run"]["source"] == "wiki" and "[[배포 순서 요약]]" in detail["run"]["report"]

        found = await pages(c)
        assert set(found) == {"배포 순서 요약", "배포", "준비", "되돌리기", "당번 요약", "당번"}
        assert found["배포 순서 요약"]["document_id"] == first and found["준비"]["kind"] == "howto"
        for made in found.values():
            assert cited(made["body"]) == [s["n"] for s in made["sources"]], "본문의 번호와 근거가 하나씩 맞는다"
            assert all(s["content"] in DEPLOY + DUTY for s in made["sources"])
        assert "되돌리기" in {p["title"] for p in found["배포 순서 요약"]["links"]}
        assert "배포 순서 요약" in {p["title"] for p in found["되돌리기"]["backlinks"]}

        documents = {d["id"]: d for d in await c.services.knowledge.documents()}
        assert {d["wiki"] for d in documents.values()} == {"done"} and documents[second]["page_id"] == found["당번 요약"]["id"]
        assert [line["title"] for line in await c.services.wiki.log()] == ["당번.md", "배포 순서.md"]
        with pytest.raises(Busy, match="반영할 문서가 없습니다"):
            await c.librarian.build()

        kinds = [e["kind"] for e in await c.runs.events(run_id) if e["kind"].startswith("wiki.")]
        assert kinds.count("wiki.reading") == kinds.count("wiki.saved") == 2 and kinds.count("wiki.written") == 6


async def test_next_document_adds_to_the_same_page(settings: Settings) -> None:
    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            assert ("- 되돌리기 (개념): 요약" in call.text) == ("당번.md" in call.text), "이미 있는 글을 알려 준다"
            return plan(("rollback", [1])) if "당번.md" in call.text else plan(("되돌리기", [3]))
        if asked_for(call) != "되돌리기":
            return page("소개 [1]")
        if "<page" not in call.text:
            return page("이전 판을 다시 배포한다 [1].", aliases=("Rollback",))
        assert "이전 판을 다시 배포한다 [1]." in call.text and '<passage n="2"' in call.text, "앞의 근거는 번호를 그대로 둔다"
        return page("이전 판을 다시 배포한다 [1]. 결정은 당번이 한다 [2].")

    async with app(settings, script) as c:
        await add(c, "배포 순서.md", DEPLOY)
        await build(c)
        await add(c, "당번.md", DUTY)
        await build(c)
        made = (await pages(c))["되돌리기"]
        assert made["version"] == 2 and [s["title"] for s in made["sources"]] == ["배포 순서.md", "당번.md"]
        assert made["aliases"] == ["Rollback"], "다른 이름으로 불러도 같은 글이다"
        assert [(r["version"], r["reason"], r["author"]) for r in made["revisions"]] == [
            (2, "당번.md", "model"),
            (1, "배포 순서.md", "model"),
        ]


async def test_page_also_reads_what_other_documents_say(settings: Settings) -> None:
    """다른 문서에 같은 이야기가 있으면 글을 쓸 때 함께 읽힌다. 위키에 넣지 않은 문서는 빼고."""
    asked: dict[str, str] = {}

    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            return plan(("당번", [1])) if "당번.md" in call.text else plan(("배포", [1]))
        asked[asked_for(call)] = call.text
        return page("문제가 생기면 당번이 정한다 [1][2]." if asked_for(call) == "당번" else "글 [1].")

    async with app(settings, script) as c:
        await add(c, "옛날 순서.md", DEPLOY.replace("화요일", "수요일"))
        await build(c, [await add(c, "배포 순서.md", DEPLOY), await add(c, "당번.md", DUTY)])
        related = asked["당번"].split("<related>")[1].split("</related>")[0]
        assert "되돌리는 결정은 당번이 한다" in related and 'n="2" document="배포 순서.md"' in related
        assert "옛날 순서" not in related
        assert "<related>" not in asked["배포"], "먼저 넣은 문서가 없다"
        assert "<related>" not in asked["당번 요약"], "문서 요약은 그 문서만 본다"
        assert [s["title"] for s in (await pages(c))["당번"]["sources"]] == ["당번.md", "배포 순서.md"]


async def test_draft_with_the_fewest_faults_is_kept(settings: Settings) -> None:
    good = "배포 하루 전에 DB를 백업하고 백업 파일은 30일 동안 보관한다 [1]."
    drafts = [f"{good} 介绍 [[없는 글]]", f"{good} 介绍", f"{good} 介绍 [9]"]

    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            return plan(("준비", [2]))
        return page(drafts.pop(0) if asked_for(call) == "준비" else "글 [1].")

    async with app(settings, script) as c:
        await add(c, "배포 순서.md", DEPLOY)
        await build(c)
        assert (await pages(c))["준비"]["body"] == f"{good} 介绍" and not drafts, "세 번까지 다시 쓰게 한다"


async def test_made_up_numbers_and_links_do_not_survive(settings: Settings) -> None:
    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            return plan(("배포", [1]), ("준비", [2]))
        if asked_for(call) == "준비" and "고칠 점" in call.last.text:
            assert "[7]" in call.last.text and "[[없는 글]]" in call.last.text
            return page("배포 하루 전에 백업한다 [1]. 배포는 [[배포]]를 본다.")
        return page("# 준비\n\n배포 하루 전에 백업한다 [1][7]. [[없는 글]]과 [[배포 순서 요약|요약]]을 본다.")

    async with app(settings, script) as c:
        await add(c, "배포 순서.md", DEPLOY)
        await build(c)
        found = await pages(c)
        assert found["준비"]["body"] == "배포 하루 전에 백업한다 [1]. 배포는 [[배포]]를 본다."
        assert found["준비"]["sources"][0]["heading"] == "배포 > 준비"
        assert found["배포"]["body"].endswith("배포 하루 전에 백업한다 [1]. 없는 글과 [[배포 순서 요약|요약]]을 본다."), (
            "끝내 고치지 않으면 코드로 고친다"
        )


async def test_page_changed_by_hand_is_only_offered_a_new_version(settings: Settings) -> None:
    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            return plan(("되돌리기", [1]))
        return page("둘째 문서까지 더한 글 [1][2]." if "<page" in call.text else "첫 문서로 쓴 글 [1].")

    async with app(settings, script) as c:
        wiki = c.services.wiki
        await add(c, "배포 순서.md", DEPLOY)
        await build(c)
        made = (await pages(c))["되돌리기"]
        assert await wiki.edit(made["id"], 1, {"title": "되돌리는 법", "body": "사람이 고친 글 [1]."})
        with pytest.raises(WikiError, match="그 사이에"):
            await wiki.edit(made["id"], 1, {"body": "옛 판을 보고 고친 글"})

        await add(c, "당번.md", DUTY)
        run_id = await build(c)
        now = (await pages(c))["되돌리는 법"]
        assert (now["body"], now["version"]) == ("사람이 고친 글 [1].", 2), "모델이 덮어쓰지 않는다"
        assert now["proposal"]["body"] == "둘째 문서까지 더한 글 [1][2]."
        assert ("proposal", "되돌리는 법") in {(t["kind"], t["title"]) for t in await wiki.troubles()}
        run = await c.runs.get(run_id)
        assert run and "고칠 것을 제안한 글" in run["report"]

        assert await wiki.accept(now["id"]) and not await wiki.accept(now["id"])
        now = (await pages(c))["되돌리는 법"]
        assert (now["version"], now["proposal"], len(now["sources"])) == (3, None, 2)
        assert await wiki.restore(now["id"], 2)
        now = (await pages(c))["되돌리는 법"]
        assert (now["version"], now["body"], now["revisions"][0]["reason"]) == (4, "사람이 고친 글 [1].", "2판으로 되돌림")
        assert (await wiki.find("되돌리기"))["id"] == now["id"], "옛 제목으로도 찾는다"  # type: ignore[index]


async def test_forgotten_facts_become_a_proposal(settings: Settings) -> None:
    """앞 문서의 내용을 빠뜨린 글은 다시 쓰게 하고, 그래도 빠졌으면 사람에게 묻는다."""
    sent_back = []

    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            return plan(("되돌리기", [1]))
        if "<page" not in call.text:
            return page("첫 문서로 쓴 글 [1].")
        sent_back.append("근거 [1]이 사라졌다" in call.last.text)
        return page("둘째 문서만 남은 글 [2].")

    async with app(settings, script) as c:
        await add(c, "배포 순서.md", DEPLOY)
        await build(c)
        await add(c, "당번.md", DUTY)
        await build(c)
        now = (await pages(c))["되돌리기"]
        assert sent_back == [False, True, True]
        assert now["body"] == "첫 문서로 쓴 글 [1]." and now["proposal"]["sources"][0]["title"] == "당번.md"
        assert await c.services.wiki.dismiss(now["id"])
        assert (await pages(c))["되돌리기"]["proposal"] is None


async def test_one_bad_page_or_document_does_not_stop_the_rest(settings: Settings) -> None:
    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            return "계획이 아니다" if "당번.md" in call.text else plan(("배포", [1]), ("준비", [2]))
        return ModelRefusalError("싫다") if asked_for(call) == "준비" else page("글 [1]. [[준비]]도 본다.")

    async with app(settings, script) as c:
        await add(c, "당번.md", DUTY)
        await add(c, "배포 순서.md", DEPLOY)
        run_id = await build(c)
        run = await c.runs.get(run_id)
        assert run and run["status"] == "done" and "정리하지 못한 문서 1개" in run["report"]
        found = await pages(c)
        assert set(found) == {"배포 순서 요약", "배포"}
        assert found["배포"]["body"] == "글 [1]. 준비도 본다.", "쓰지 못한 글로 가는 링크는 남기지 않는다"
        assert {d["title"]: d["wiki"] for d in await c.services.knowledge.documents()} == {"배포 순서.md": "done", "당번.md": ""}
        notices = [e["data"]["text"] for e in await c.runs.events(run_id) if e["kind"] == "notice"]
        assert len(notices) == 3 and any("준비" in n for n in notices)

    async with app(settings, lambda _: "형식이 틀린 답") as c:  # 하나도 못 쓰면 실패다
        run_id = await build(c)
        run = await c.runs.get(run_id)
        assert run and run["status"] == "failed" and "당번.md" in run["error"]


async def test_unusable_model_pauses_the_build(settings: Settings) -> None:
    """로그인이 풀린 것은 문서 탓이 아니다. 고친 뒤 이어서 하면 다 쓴 글은 다시 쓰지 않는다."""
    broken, written = True, []

    async def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            return plan(("배포", [1]))
        if broken and asked_for(call) == "배포":
            await asyncio.sleep(0.3)
            return ModelAuthenticationError("로그인 필요")
        written.append(asked_for(call))
        return page("글 [1].")

    async with app(settings, script) as c:
        await add(c, "배포 순서.md", DEPLOY)
        run_id = await build(c)
        assert await status(c, run_id) == "failed" and not await c.services.wiki.pages()
        broken = False
        await c.manager.resume(run_id)
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "done"
        assert sorted(written) == ["배포", "배포 순서 요약"]
        with pytest.raises(Busy):
            await c.manager.fork(run_id, "아무거나")
        assert await c.manager.checkpoints(run_id) == []


async def test_long_document_is_read_in_parts(settings: Settings) -> None:
    seen = []

    def script(call: Call) -> Any:
        if call.schema == "WikiPlan":
            seen.append(call.text.split("<document", 1)[1].split(">", 1)[0])
            return plan()
        old = call.text.split("<page", 1)[-1] if "<page" in call.text else ""
        return page("앞부분 [1]. 뒷부분 [26]." if "앞부분" in old else "앞부분 [1].")

    text = "\n\n".join(f"{i}번째 문단이다. " + "가나다라 " * 180 for i in range(40))
    async with app(settings, script) as c:
        document = await add(c, "긴 문서.md", text)
        run_id = await build(c)
        assert seen == [' part="1/2"', ' part="2/2"'], await c.runs.get(run_id)
        [made] = (await pages(c)).values()
        assert made["version"] == 2 and len(made["sources"]) == 2
        # 같은 부분을 다시 저장해도 한 번만 남는다(저장한 직후에 서버가 꺼졌을 때)
        again = {"id": document, "title": "긴 문서.md", "part": 1, "parts": 2}
        saved = await c.services.wiki.save(run_id, again, [])
        assert [p["title"] for p in saved] == ["긴 문서 요약"] and len(await c.services.wiki.log()) == 2


# 문서가 바뀔 때 -----------------------------------------------------


async def test_pages_know_when_their_documents_go(settings: Settings) -> None:
    settings.demo_delay = 0
    async with open_container(settings) as c:
        wiki, knowledge = c.services.wiki, c.services.knowledge
        old = await add(c, "배포 순서.md", DEPLOY)
        await build(c)
        newer = await add(c, "배포 순서.md", DEPLOY.replace("30일", "90일"))
        assert [d["id"] for d in await knowledge.same_name("배포 순서.md", newer)] == [old]
        assert await knowledge.remove(old)
        found = await pages(c)
        assert found["되돌리기"]["sources"][0]["document_id"] == newer, "새 문서에 그대로 있는 근거는 새 문서로 잇는다"
        assert found["준비"]["sources"][0]["document_id"] is None and "30일" in found["준비"]["sources"][0]["content"]
        assert "gone" in {t["kind"] for t in await wiki.troubles() if t["title"] == "준비"}

        await build(c)
        now = (await pages(c))["준비"]
        assert now["version"] == 2 and [s["document_id"] for s in now["sources"]] == [None, newer]


async def test_web_page_is_updated_in_place(settings: Settings) -> None:
    settings.demo_delay = 0
    async with open_container(settings) as c:
        knowledge, url = c.services.knowledge, "https://example.com/deploy"
        document, change = await knowledge.add_link(url, "배포 안내", DEPLOY)
        assert change == "created" and (await knowledge.add_link(url, "배포 안내", DEPLOY)) == (document, "same")
        await build(c)
        assert await knowledge.add_link(url, "새 배포 안내", DEPLOY.replace("30일", "90일")) == (document, "updated")
        [row] = await knowledge.documents()
        assert (row["title"], row["wiki"], row["status"]) == ("새 배포 안내", "", "ready")
        assert "90일" in (await knowledge.search("백업 보관"))[0].page_content
        gone = {t["title"] for t in await c.services.wiki.troubles() if t["kind"] == "gone"}
        assert "준비" in gone and "되돌리기" not in gone


async def test_export_opens_elsewhere(settings: Settings) -> None:
    async with app(settings, lambda _: page("")) as c:
        wiki = c.services.wiki
        common = {"kind": "concept", "summary": "한 줄", "reason": "직접 씀"}
        await wiki.create(title='A/B "시험"', aliases=["AB"], body="둘을 견준다.", **common)
        await wiki.create(title="결과", aliases=[], body='[[ab]]와 [[A/B "시험"|그 시험]]을 본다. `[[그대로]]`', **common)
        with pytest.raises(WikiError, match="이미 있는 글"):
            await wiki.create(title="ab", aliases=[], body="같은 이름", **common)
        with zipfile.ZipFile(io.BytesIO(await wiki.export())) as file:
            names = set(file.namelist())
            text = file.read("wiki/결과.md").decode()
        assert names == {"wiki/A-B -시험-.md", "wiki/결과.md", "index.md", "log.md"}
        assert "[[A-B -시험-|ab]]와 [[A-B -시험-|그 시험]]을 본다. `[[그대로]]`" in text
        assert linked((await pages(c))["결과"]["body"]) == ["ab", 'A/B "시험"']


# 묻기 ------------------------------------------------------------


async def test_answers_point_at_the_passages_they_used(settings: Settings) -> None:
    calls: list[Call] = []

    def script(call: Call) -> Any:
        calls.append(call)
        if len(calls) == 1:
            backup = next(n for n in range(1, 9) if "30일" in call.text.split(f'<passage n="{n}"')[-1].split("</passage>")[0])
            return f"30일 동안 보관합니다 [{backup}, 99]."
        if len(calls) == 2:
            assert not any(cited(m.text) for m in call.messages if isinstance(m, AIMessage)), "앞 답의 번호는 이번 번호와 다르다"
            assert "30일" in call.last.text, "앞 답의 근거를 다시 보여 준다"
            return use("search_knowledge", query="당번 결정")
        n = call.last.text.split("한 주씩")[0].rsplit('<passage n="', 1)[1].split('"')[0]
        return f"당번이 결정합니다 [{n}]."

    async with app(settings, script) as c:
        await add(c, "배포 순서.md", DEPLOY)
        run_id = await c.librarian.ask("백업 파일은 얼마나 보관해?")
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail and detail["run"]["status"] == "done", detail and detail["run"]["error"]
        turn = detail["turns"][0]
        assert turn["report"] == "30일 동안 보관합니다 [1]." and [s["n"] for s in turn["sources"]] == [1]
        assert "30일" in turn["sources"][0]["content"] and turn["sources"][0]["title"] == "배포 순서.md"

        await add(c, "당번.md", DUTY)
        await c.manager.send(run_id, "그건 누가 정해?")
        await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail and detail["turns"][1]["report"] == "당번이 결정합니다 [1]."
        assert detail["turns"][1]["sources"][0]["title"] == "당번.md"
        assert [r["id"] for r in await c.runs.find(sources=["ask"])] == [run_id] and not await c.runs.find()

        kept = await c.services.wiki.page(await c.librarian.keep(run_id, 2))
        assert kept and (kept["title"], kept["kind"], kept["summary"]) == ("그건 누가 정해?", "answer", "당번이 결정합니다.")
        assert kept["sources"][0]["title"] == "당번.md"
        again = await c.services.wiki.page(await c.librarian.keep(run_id, 2))
        assert again and again["title"] == "그건 누가 정해? (2)"
        with pytest.raises(NotFound):
            await c.librarian.keep(run_id, 9)


async def test_nothing_registered_needs_no_model(settings: Settings) -> None:
    async with app(settings, lambda _: AssertionError("부르면 안 된다")) as c:
        run_id = await c.librarian.ask("아무거나")
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run and run["status"] == "done" and "등록한 문서가 없습니다" in run["report"] and run["model_calls"] == 0


async def test_knowledge_has_its_own_model(settings: Settings) -> None:
    async with app(settings, lambda _: "답") as c:
        await add(c, "당번.md", DUTY)
        await c.config.save({"knowledge_model": "demo:own", "knowledge_effort": "high"})
        for given, wanted in ((("", ""), ("demo:own", "high")), (("demo:other", "low"), ("demo:other", "low"))):
            run_id = await c.librarian.ask("당번은?", *given)
            await c.manager.wait(run_id)
            asked = c.services.models.asked  # type: ignore[attr-defined]
            assert [(spec, effort) for spec, effort, light in asked if not light][-1] == wanted


async def test_agents_read_the_wiki_with_links_back(settings: Settings) -> None:
    heard: list[str] = []

    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            assert "- 배포 규칙: 언제 배포하는지" in call.text, "어떤 글이 있는지 미리 알려 준다"
            return lead(step("find", role="researcher"))
        results = [m.text for m in call.messages if m.type == "tool"]
        heard[:] = results
        todo = [use("search_knowledge", query="배포 화요일"), use("read_wiki", title="배포규칙"), use("read_wiki", title="배포 규칙")]
        return todo[len(results)] if len(results) < len(todo) else "끝"

    async with app(settings, script) as c:
        document = await add(c, "배포 순서.md", DEPLOY)
        source = {"n": 1, "document_id": document, "position": 0, "title": "배포 순서.md", "heading": "배포", "content": "매주 화요일"}
        await c.services.wiki.create(
            title="배포 규칙", kind="concept", summary="언제 배포하는지", aliases=[], body="화요일 [1].", sources=[source], reason="직접 씀"
        )
        run_id = await c.manager.create("언제 배포해?", RunOptions(approval="none"))
        await c.manager.wait(run_id)
        assert await status(c, run_id) == "done"
        assert f'link="/knowledge?doc={document}&amp;at=0"' in heard[0] and "<wiki title=" in heard[0]
        assert "없는 글이다" in heard[1] and "배포 규칙" in heard[1]
        assert f"[1] 배포 순서.md › 배포 (/knowledge?doc={document}&at=0)" in heard[2]
