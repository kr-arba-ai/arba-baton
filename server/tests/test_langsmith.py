"""LangSmith로 보내는 기록. 진짜 서비스 대신 이 PC에 띄운 서버가 받는다."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import ToolMessage
from langsmith import run_trees, utils

from baton.guard.langsmith import mask_exports
from tests.fakes import Call, lead, step, use
from tests.test_graph import run


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """LangSmith로 나간 요청들의 내용."""
    bodies: list[str] = []

    class Receiver(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._reply(b"{}")  # 서버의 사정을 묻는다. 비워 두면 기본값대로 보낸다

        def do_POST(self) -> None:
            bodies.append(self.rfile.read(int(self.headers["content-length"])).decode("utf-8", "replace"))
            self._reply(b"{}")

        def _reply(self, body: bytes) -> None:
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("LANGSMITH_ENDPOINT", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("LANGSMITH_API_KEY", "시험".encode().hex())
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_DISABLE_RUN_COMPRESSION", "true")
    monkeypatch.setattr(run_trees, "_CLIENT", None)
    utils.get_env_var.cache_clear()
    yield bodies
    monkeypatch.undo()
    utils.get_env_var.cache_clear()
    server.shutdown()
    server.server_close()


def test_off_by_default() -> None:
    assert not mask_exports()


async def test_private_values_never_leave(sent: list[str], tmp_path: Path) -> None:
    def script(call: Call) -> Any:
        if call.schema == "LeadReply":
            return lead(step("w", role="developer", outputs=["card.txt"]))
        if isinstance(call.last, ToolMessage):
            return "연락처를 적었다"
        return use("write_file", path="card.txt", content="전화 010-9876-5432")

    assert mask_exports()
    # 작업에서 가리기를 껐어도 LangSmith로는 가려서 보낸다
    await run(script, tmp_path, goal="내 번호 010-9876-5432로 명함을 만들어 줘", privacy=False)
    client = run_trees.get_cached_client()
    client.flush()
    everything = "".join(sent)
    assert "dispatch" in everything and "write_file" in everything, "노드와 도구가 기록된다"
    assert "[PHONE_1]" in everything and "9876-5432" not in everything
