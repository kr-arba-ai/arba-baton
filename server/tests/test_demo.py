"""데모 모델로 처음부터 끝까지. 키 없이 켰을 때 사용자가 보는 흐름과 같다."""

from __future__ import annotations

from baton.config import Settings
from baton.container import open_container
from baton.domain.policy import RunOptions
from baton.runtime.approvals import Decision


async def test_demo_shows_the_whole_flow(settings: Settings) -> None:
    settings.demo_delay = 0
    async with open_container(settings) as c:
        await c.config.save({"efforts": {"demo:team": "low"}, "light_effort": "high"})
        run_id = await c.manager.create("팀 점심 투표 페이지와 안내문을 만들어 줘", RunOptions())
        asked = []
        await c.manager.wait(run_id)
        while pending := await c.services.approvals.pending():
            for approval in pending:
                asked.append(approval["kind"])
                answer = Decision(action="answer", message="12:00") if approval["kind"] == "question" else Decision(action="approve")
                await c.manager.decide(approval["id"], answer)
            await c.manager.wait(run_id)
        detail = await c.runs.detail(run_id)
        assert detail is not None
        assert detail["run"]["status"] == "done", detail["run"]["error"]
        assert asked == ["plan", "question", "tool"]
        assert {s["id"]: (s["status"], s["attempt"]) for s in detail["steps"]} == {
            "survey": ("done", 1),
            "page": ("done", 1),
            "guide": ("done", 2),
        }
        folder = c.manager.folder(run_id)
        assert 'DEADLINE = "12:00"' in (folder / "index.html").read_text("utf-8")
        assert "12:00에 마감" in (folder / "안내문.md").read_text("utf-8")
        assert "12:00" in detail["run"]["report"]
        assert "HTML 문법도 확인했습니다" in next(s["output"] for s in detail["steps"] if s["id"] == "page")
        levels = {(call["node"] == "verify", call["effort"]) for call in await c.runs.calls(run_id)}
        assert levels == {(False, "low"), (True, "high")}, "결과 확인은 가벼운 모델에 정한 만큼, 나머지는 기본 모델에 정한 만큼 생각한다"


async def test_demo_plan_can_be_sent_back(settings: Settings) -> None:
    settings.demo_delay = 0
    async with open_container(settings) as c:
        run_id = await c.manager.create("팀 점심 투표 페이지와 안내문을 만들어 줘", RunOptions())
        for feedback, steps in (("더 간단하게 해 줘", 3), ("안내문은 빼 줘", 2)):
            await c.manager.wait(run_id)
            [approval] = await c.services.approvals.pending()
            await c.manager.decide(approval["id"], Decision(action="reject", message=feedback))
            await c.manager.wait(run_id)
            [approval] = await c.services.approvals.pending()
            assert approval["kind"] == "plan" and len(approval["detail"]["steps"]) == steps


async def test_demo_answers_directly(settings: Settings) -> None:
    settings.demo_delay = 0
    async with open_container(settings) as c:
        run_id = await c.manager.create("너는 누구야?", RunOptions(effort="max"))
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None and "데모 모델" in run["report"]
        assert [call["effort"] for call in await c.runs.calls(run_id)] == ["high"], "모델에 있는 가장 가까운 정도로 부르고, 그것을 남긴다"


async def test_demo_stands_in_for_a_missing_model(settings: Settings) -> None:
    settings.demo_delay = 0
    async with open_container(settings) as c:
        own = {"fallback_models": ["demo:team"], "fallback_efforts": {"demo:team": "high"}, "efforts": {"demo:team": "low"}}
        await c.config.save(own)
        run_id = await c.manager.create("너는 누구야?", RunOptions(model="claude-code:claude-haiku-5-5"))
        await c.manager.wait(run_id)
        run = await c.runs.get(run_id)
        assert run is not None and "데모 모델" in run["report"]
        calls = [(call["model"], call["status"], call["effort"]) for call in await c.runs.calls(run_id)]
        assert calls == [("claude-code:claude-haiku-5-5", "error", ""), ("demo:team", "ok", "high")], "대신 쓸 때의 정도는 평소와 따로다"
