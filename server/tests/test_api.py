"""진짜 서버를 켜고 HTTP로 시험한다. 실시간 전송까지 보려면 응답이 흘러야 해서 가짜 전송(ASGITransport)으로는 안 된다."""

from __future__ import annotations

import asyncio
import json
import mimetypes
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastmcp import Client
from fastmcp.exceptions import ToolError
from pydantic import SecretStr

from baton.app import UnsafeHost, create_app
from baton.config import Settings

LEAVE = "# 연차\n\n연차는 사흘 전에 신청한다.\n\n# 병가\n\n병가는 그날 알린다."


@asynccontextmanager
async def serve(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    settings.demo_delay = 0
    server = uvicorn.Server(uvicorn.Config(create_app(settings), port=0, log_config=None, timeout_graceful_shutdown=1))
    task = asyncio.create_task(server.serve())
    while not server.started:
        assert not task.done(), task.exception()
        await asyncio.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=30) as http:
            yield http
    finally:
        server.should_exit = True
        await task


@pytest.fixture
async def http(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    async with serve(settings) as client:
        yield client


async def follow(http: httpx.AsyncClient, url: str, until: Callable[[dict[str, Any]], bool], **headers: str) -> list[dict[str, Any]]:
    seen = []
    async with asyncio.timeout(20), http.stream("GET", url, headers=headers) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        async for line in response.aiter_lines():
            if line.startswith("data:"):
                seen.append(json.loads(line[5:]))
                if until(seen[-1]):
                    break
    return seen


async def start(http: httpx.AsyncClient, message: str, **body: Any) -> str:
    response = await http.post("/api/runs", json={"message": message} | body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def reached(*statuses: str) -> Callable[[dict[str, Any]], bool]:
    return lambda e: e["kind"] == "run.status" and e["data"]["status"] in statuses


async def test_run_over_http(http: httpx.AsyncClient) -> None:
    run_id = await start(http, "점심 투표 페이지를 만들어 줘")
    events = await follow(http, f"/api/runs/{run_id}/events", reached("waiting"))
    kinds = [e["kind"] for e in events]
    assert "plan.ready" in kinds and "draft" in kinds, "만들어지는 중인 계획도 보인다"

    pending = (await http.get("/api/approvals")).json()
    assert [(a["run_id"], a["kind"]) for a in pending] == [(run_id, "plan")]

    # 끊겼다가 다시 연결하면 브라우저가 마지막 번호를 알려 준다. 그 뒤의 것만 와야 한다.
    last = max(e["seq"] for e in events if "seq" in e)
    listening = asyncio.create_task(follow(http, f"/api/runs/{run_id}/events", reached("waiting"), **{"Last-Event-ID": str(last)}))
    await asyncio.sleep(0.1)
    assert (await http.post(f"/api/approvals/{pending[0]['id']}", json={"action": "approve"})).status_code == 204
    more = await listening
    numbers = [e["seq"] for e in more if "seq" in e]
    assert numbers == list(range(last + 1, last + 1 + len(numbers)))

    again = await http.post(f"/api/approvals/{pending[0]['id']}", json={"action": "approve"})
    assert again.status_code == 409

    detail = (await http.get(f"/api/runs/{run_id}")).json()
    assert detail["run"]["status"] == "waiting" and detail["run"]["waiting_for"] == 1
    assert detail["last_seq"] == numbers[-1]
    assert "vault" not in detail["run"], "가린 값의 원본은 내보내지 않는다"

    assert (await http.delete(f"/api/runs/{run_id}")).status_code == 204
    assert (await http.get(f"/api/runs/{run_id}")).status_code == 404


async def test_files(http: httpx.AsyncClient) -> None:
    sent = await http.post("/api/uploads", files=[("files", ("../메모:1.html", b"<script>1</script>"))])
    upload = sent.json()[0]
    assert upload["name"] == "메모_1.html"
    run_id = await start(http, "안녕", files=[upload["id"]])
    files = (await http.get(f"/api/runs/{run_id}/files")).json()
    assert [f["path"] for f in files] == ["inputs/메모_1.html"]
    got = await http.get(f"/api/runs/{run_id}/files/inputs/메모_1.html")
    assert got.text == "<script>1</script>" and got.headers["content-type"] == "text/html; charset=utf-8"
    assert got.headers["content-security-policy"].startswith("sandbox"), "에이전트가 만든 페이지는 이 앱의 권한을 갖지 못한다"
    assert (await http.get(f"/api/runs/{run_id}/files/..%2F..%2Fsecret")).status_code in (400, 404)
    assert (await http.get(f"/api/runs/{run_id}/archive")).content[:2] == b"PK"
    assert (await http.post("/api/runs", json={"message": "x", "files": ["../.."]})).status_code == 422


async def test_errors_are_explained(http: httpx.AsyncClient) -> None:
    assert (await http.post("/api/runs", json={"message": "x", "options": {"model": "없는것"}})).status_code == 422
    assert (await http.post("/api/runs/none/resume")).status_code == 404
    assert (await http.get("/api/nowhere")).status_code == 404

    run_id = await start(http, "점심 투표 페이지")
    await follow(http, f"/api/runs/{run_id}/events", reached("waiting"))
    approval = (await http.get("/api/approvals")).json()[0]
    step = approval["detail"]["steps"][0]
    bad = await http.post(f"/api/approvals/{approval['id']}", json={"action": "edit", "steps": [step | {"role": "nobody"}]})
    assert bad.status_code == 422 and "nobody" in bad.json()["problems"][0]


async def test_foreign_pages_cannot_call_the_api(http: httpx.AsyncClient) -> None:
    assert (await http.get("/api/health", headers={"Host": "evil.example"})).status_code == 421
    assert (await http.post("/api/runs", json={"message": "x"}, headers={"Origin": "http://evil.example"})).status_code == 403
    assert (await http.get("/api/health", headers={"Origin": "null"})).status_code == 403, "작업 파일의 sandbox 안에서 온 요청"
    own = str(http.base_url).rstrip("/")
    ok = await http.get("/api/health", headers={"Origin": own})
    assert ok.status_code == 200 and ok.headers["x-content-type-options"] == "nosniff"


async def test_access_token(settings: Settings) -> None:
    with pytest.raises(UnsafeHost):
        create_app(settings.model_copy(update={"host": "0.0.0.0"}))
    settings.access_token = SecretStr("open-sesame")
    async with serve(settings) as http:
        assert (await http.get("/api/runs")).status_code == 401
        assert (await http.get("/api/runs", headers={"Authorization": "Bearer open-sesame"})).status_code == 200
        assert (await http.post("/api/login", json={"token": "틀린 키"})).status_code == 401
        assert (await http.post("/api/login", json={"token": "open-sesame"})).status_code == 204
        assert "open-sesame" not in str(http.cookies) and (await http.get("/api/runs")).status_code == 200


async def test_knowledge_and_settings(http: httpx.AsyncClient) -> None:
    added = await http.post("/api/documents", json={"title": "휴가 규정.md", "text": "# 연차\n\n연차는 사흘 전에 신청한다."})
    assert added.json()["created"] is True
    again = await http.post("/api/documents", json={"title": "휴가 규정.md", "text": "# 연차\n\n연차는 사흘 전에 신청한다."})
    assert again.json() == added.json() | {"created": False}
    found = (await http.get("/api/documents/search", params={"q": "연차 신청"})).json()
    assert found[0]["title"] == "휴가 규정.md" and "사흘" in found[0]["content"]

    chosen = {"approval": "risky", "model": "demo:team", "effort": "high", "grants": ["command:rm"]}
    assert (await http.patch("/api/settings", json={"efforts": {"demo:team": "low"}, "options": chosen})).status_code == 204
    values = (await http.get("/api/settings")).json()
    options = values["options"]
    assert values["efforts"] == {"demo:team": "low"} and options["approval"] == "risky" and "grants" not in options
    assert options["model"] == options["effort"] == "", "작업에서 고른 모델과 정도는 기본값이 되지 않는다"
    assert (values["light_effort"], values["fallback_efforts"]) == ("", {})
    own = {"light_effort": "none", "fallback_models": ["demo:team"], "fallback_efforts": {"demo:team": "high"}}
    assert (await http.patch("/api/settings", json=own)).status_code == 204
    assert (await http.get("/api/settings")).json() == values | own, "보낸 것만 바뀐다"
    assert (await http.patch("/api/settings", json={"light_effort": ""})).status_code == 204
    assert (await http.get("/api/settings")).json()["light_effort"] == ""
    for wrong in ({"efforts": {"demo:team": "ultra"}}, {"light_effort": "ultra"}, {"fallback_efforts": {"team": "low"}}):
        assert (await http.patch("/api/settings", json=wrong)).status_code == 422

    answers = await asyncio.gather(*(http.get("/api/models") for _ in range(4)))  # 화면을 열면 한꺼번에 여러 번 부른다
    assert [a.status_code for a in answers] == [200] * 4
    providers = {p["id"]: p for p in answers[0].json()}
    (team,) = providers["demo"]["models"]
    assert providers["demo"]["ready"] and team["efforts"] == ["low", "medium", "high"]
    assert (team["effort"], team["light_effort"]) == ("medium", "low")
    assert len(providers["anthropic"]["models"]) > 3
    graphs = {name: {n["id"] for n in g["nodes"]} for name, g in (await http.get("/api/graph")).json()["graphs"].items()}
    assert {"prepare", "plan", "confirm", "dispatch", "review", "report"} <= graphs["run"]
    assert {"pick", "plan", "write", "save"} <= graphs["wiki"] and {"search", "answer"} <= graphs["ask"]


async def test_wiki(http: httpx.AsyncClient) -> None:
    added = (await http.post("/api/documents", json={"title": "휴가 규정.md", "text": LEAVE})).json()
    assert added["same_name"] == [] and (await http.get("/api/wiki")).json() == {"pages": [], "log": [], "troubles": [], "run": None}
    run_id = (await http.post("/api/wiki/build", json={"documents": [added["id"]]})).json()["id"]
    events = await follow(http, f"/api/runs/{run_id}/events", reached("done", "failed"))
    assert events[-1]["data"]["status"] == "done", events[-1]
    assert (await http.post("/api/wiki/build", json={})).status_code == 409
    assert (await http.get("/api/runs")).json() == [], "위키 정리는 작업 목록에 섞이지 않는다"

    wiki = (await http.get("/api/wiki")).json()
    assert wiki["run"]["id"] == run_id and wiki["log"][0]["title"] == "휴가 규정.md"
    pages = {p["title"]: p["id"] for p in wiki["pages"]}
    page = (await http.get(f"/api/wiki/pages/{pages['연차']}")).json()
    change = {k: page[k] for k in ("title", "kind", "summary", "aliases", "version")} | {"body": "연차는 [[휴가 규정 요약]]을 본다 [1]."}
    where = f"/api/wiki/pages/{page['id']}"
    assert (await http.put(where, json=change)).status_code == 204
    old = await http.put(where, json=change)
    assert old.status_code == 409 and "그 사이에" in old.json()["detail"]
    now = (await http.get(where)).json()
    assert (now["version"], now["edited"], [p["title"] for p in now["links"]]) == (2, True, ["휴가 규정 요약"])
    assert (await http.get(f"{where}/revisions/1")).json()["body"] == page["body"]
    assert (await http.post(f"{where}/restore", json={"version": 1})).status_code == 204
    assert (await http.get(where)).json()["body"] == page["body"]
    assert (await http.post(f"{where}/proposal", json={"accept": True})).status_code == 404

    own = {"title": "[팀] 규칙", "body": "직접 쓴 글"}
    made = (await http.post("/api/wiki/pages", json=own)).json()["id"]
    assert (await http.get(f"/api/wiki/pages/{made}")).json()["title"] == "팀 규칙", "링크 문법을 깨는 글자는 뺀다"
    assert (await http.post("/api/wiki/pages", json=own)).status_code == 409
    assert (await http.post("/api/wiki/pages", json=own | {"title": "[[ ]]"})).status_code == 422
    assert (await http.delete(f"/api/wiki/pages/{made}")).status_code == 204
    assert (await http.get(f"/api/wiki/pages/{made}")).status_code == 404
    file = await http.get("/api/wiki/export")
    assert file.content[:2] == b"PK" and "baton-wiki.zip" in file.headers["content-disposition"]


async def test_ask(http: httpx.AsyncClient) -> None:
    await http.post("/api/documents", json={"title": "휴가 규정.md", "text": LEAVE})
    run_id = (await http.post("/api/ask", json={"question": "연차는 언제까지 신청해?"})).json()["id"]
    events = await follow(http, f"/api/runs/{run_id}/events", reached("done", "failed"))
    assert any(e["kind"] == "delta" for e in events), "쓰는 동안의 글자도 흘러온다"
    ready = next(e["data"] for e in events if e["kind"] == "report.ready")
    assert "사흘 전에 신청한다. [1]" in ready["report"] and ready["sources"][0]["title"] == "휴가 규정.md"
    detail = (await http.get(f"/api/runs/{run_id}")).json()
    assert detail["turns"][0]["sources"] == ready["sources"] and detail["run"]["source"] == "ask"
    assert [a["title"] for a in (await http.get("/api/ask")).json()] == ["연차는 언제까지 신청해?"]
    kept = (await http.post("/api/wiki/answers", json={"run_id": run_id, "turn": 1})).json()["id"]
    assert (await http.get(f"/api/wiki/pages/{kept}")).json()["kind"] == "answer"
    assert (await http.post("/api/ask", json={"question": "x", "model": "없는것"})).status_code == 422


async def test_new_documents_can_go_straight_to_the_wiki(http: httpx.AsyncClient) -> None:
    own = {"knowledge_model": "demo:team", "knowledge_effort": "low", "wiki_auto": True, "wiki_rules": "짧게 쓴다"}
    assert (await http.patch("/api/settings", json=own)).status_code == 204
    assert (await http.patch("/api/settings", json={"knowledge_model": "모르는것"})).status_code == 422
    assert own.items() <= (await http.get("/api/settings")).json().items()
    await http.post("/api/documents", json={"title": "휴가 규정.md", "text": LEAVE})
    run = (await http.get("/api/wiki")).json()["run"]
    await follow(http, f"/api/runs/{run['id']}/events", reached("done", "failed"))
    assert "연차" in {p["title"] for p in (await http.get("/api/wiki")).json()["pages"]}


async def test_web_pages_become_documents(http: httpx.AsyncClient, site: str) -> None:
    added = (await http.post("/api/documents/link", json={"url": f"{site}/guide"})).json()
    assert added["title"] == "출장 안내" and added["created"] and not added["updated"]
    [chunk, *_] = (await http.get(f"/api/documents/{added['id']}")).json()
    assert chunk["heading"] == "출장 > 신청" and "닷새 전" in chunk["content"]
    assert (await http.get("/api/documents")).json()[0]["source"] == f"{site}/guide"
    again = (await http.post("/api/documents/link", json={"url": f"{site}/guide"})).json()
    assert (again["id"], again["created"], again["updated"]) == (added["id"], False, False)
    for bad in ("/none", "/empty", "/inside"):
        refused = await http.post("/api/documents/link", json={"url": site + bad})
        assert refused.status_code == 422 and refused.json()["detail"]


async def test_agents(http: httpx.AsyncClient) -> None:
    body = {"name": "Translator", "summary": "번역한다", "prompt": "번역하라", "tools": ["read"]}
    made = (await http.post("/api/agents", json=body)).json()["id"]
    assert made == "translator"
    assert (await http.post("/api/agents", json=body | {"tools": ["없음"]})).status_code == 422
    team = (await http.get("/api/agents")).json()["agents"]
    writer = next(a for a in team if a["id"] == "writer")
    change = {k: writer[k] for k in ("name", "summary", "prompt", "tools", "model", "effort", "enabled")} | {"prompt": "짧게 써라"}
    assert (await http.put("/api/agents/writer", json=change)).status_code == 204
    team = {a["id"]: a for a in (await http.get("/api/agents")).json()["agents"]}
    assert team["writer"]["changed"] and team["writer"]["prompt"] == "짧게 써라" and "translator" in team
    await http.delete("/api/agents/writer")
    await http.delete("/api/agents/translator")
    team = {a["id"]: a for a in (await http.get("/api/agents")).json()["agents"]}
    assert not team["writer"]["changed"] and team["writer"]["prompt"] == writer["prompt"] and "translator" not in team


async def test_mcp_secrets_stay_on_the_server(http: httpx.AsyncClient) -> None:
    body = {"name": "docs", "config": {"url": "http://127.0.0.1:9/mcp", "headers": {"X-Key": "비밀", "Y": "Bearer ${TOKEN}"}}}
    server_id = (await http.post("/api/mcp-servers", json=body)).json()["id"]
    shown = (await http.get("/api/mcp-servers")).json()[0]
    assert "연결하지 못했습니다" in shown["error"], "연결에 실패한 까닭을 보여 준다"
    headers = shown["config"]["headers"]
    assert headers["Y"] == "Bearer ${TOKEN}" and headers["X-Key"] != "비밀"
    # 가려진 값을 그대로 다시 저장해도 원래 값이 남아 있어야 한다
    await http.put(f"/api/mcp-servers/{server_id}", json=body | {"config": shown["config"], "enabled": False})
    assert (await http.post("/api/mcp-servers", json=body | {"config": {"command": "x", "url": "y"}})).status_code == 422
    assert (await http.delete(f"/api/mcp-servers/{server_id}")).status_code == 204


async def test_evaluation(http: httpx.AsyncClient) -> None:
    checks = [{"type": "contains", "text": "데모 모델"}, {"type": "regex", "pattern": "^찾을 수 없는 글$"}]
    cases = [{"name": "소개", "goal": "너는 누구야?", "checks": checks[:1]}, {"name": "틀림", "goal": "안녕", "checks": checks}]
    set_id = (await http.post("/api/evals", json={"name": "점검", "cases": cases})).json()["id"]
    await http.post(f"/api/evals/{set_id}/runs", json={"label": "처음", "repeat": 2})
    async with asyncio.timeout(30):
        while (detail := (await http.get(f"/api/evals/{set_id}")).json())["runs"][0]["status"] == "running":
            await asyncio.sleep(0.1)
    results = detail["runs"][0]["results"]
    by_case = {c["name"]: [r["status"] for r in results if r["case_id"] == c["id"]] for c in detail["cases"]}
    assert by_case == {"소개": ["passed"] * 2, "틀림": ["failed"] * 2}
    assert {r["score"] for r in results if r["status"] == "failed"} == {0.5}
    assert (await http.get("/api/runs")).json() == [], "평가로 돌린 작업은 목록에 섞이지 않는다"
    assert (await http.get("/api/evals")).json()[0]["last_passed"] == 0.5
    assert (await http.get("/api/usage")).json()["total"]["calls"] == 4


async def test_other_agents_can_use_it_over_mcp(http: httpx.AsyncClient) -> None:
    async with Client(f"{str(http.base_url).rstrip('/')}/mcp") as client:
        assert {t.name for t in await client.list_tools()} == {"run_task", "get_task", "list_tasks", "search_knowledge", "read_wiki"}
        done = (await client.call_tool("run_task", {"goal": "너는 누구야?"})).data
        assert done["status"] == "done" and "데모 모델" in done["report"]
        assert (await client.call_tool("get_task", {"task_id": done["id"]})).data["title"] == done["title"]

        document = (await http.post("/api/documents", json={"title": "휴가 규정.md", "text": LEAVE})).json()["id"]
        run_id = (await http.post("/api/wiki/build", json={})).json()["id"]
        await follow(http, f"/api/runs/{run_id}/events", reached("done", "failed"))
        [found, *_] = (await client.call_tool("search_knowledge", {"query": "연차 신청"})).structured_content["result"]
        assert found["title"] == "휴가 규정.md" and found["url"].endswith(f"/knowledge?doc={document}&at=0")
        listed = (await client.call_tool("read_wiki", {})).data["pages"]
        assert "연차" in {p["title"] for p in listed}
        read = (await client.call_tool("read_wiki", {"title": "연차"})).data
        assert "사흘 전에 신청한다. [1]" in read["body"] and read["sources"][0]["title"] == "휴가 규정.md"
        with pytest.raises(ToolError, match="없는 글"):
            await client.call_tool("read_wiki", {"title": "없는 것"})


async def test_scripts_run_whatever_the_registry_says(settings: Settings, tmp_path: Path) -> None:
    """Windows의 다른 프로그램이 .js를 글로 등록해 두어도 화면이 열린다."""
    mimetypes.add_type("text/plain", ".js")
    settings.web_dir = tmp_path / "web"
    (settings.web_dir / "assets").mkdir(parents=True)
    (settings.web_dir / "index.html").write_text("<p>화면</p>", "utf-8")
    (settings.web_dir / "assets" / "app.js").write_text("1", "utf-8")
    async with serve(settings) as http:
        assert (await http.get("/runs/abc")).text == "<p>화면</p>", "모르는 주소는 화면이 알아서 한다"
        assert (await http.get("/assets/app.js")).headers["content-type"].startswith("text/javascript")
        assert (await http.get("/api/none")).status_code == 404
