"""가짜 CLI들이 함께 쓰는 것. 진짜처럼 따로 뜨는 프로세스라 시험과는 표준 입출력과 `FAKE_LOG` 폴더로만 이어진다."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx

CALLS = [{"a": 1, "b": 2}, {"a": 30, "b": 4}]  # '더해'라고 하면 부르는 도구 `add`의 인자
TRIP = {"city": "서울", "count": 3}  # 정한 모양으로 답하라고 하면 내는 값


def out(**message: Any) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def log(**entry: Any) -> None:
    """프로세스마다 다른 파일에 남긴다. Windows에서는 여럿이 한 파일 끝에 쓰면 서로 덮어쓴다."""
    with (Path(os.environ["FAKE_LOG"]) / f"{os.getpid()}.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def halves(text: str) -> tuple[str, str]:
    return text[: len(text) // 2], text[len(text) // 2 :]


def call_tool(url: str, headers: Mapping[str, str], name: str, arguments: dict[str, Any], **meta: Any) -> str:
    """진짜로 MCP 서버에 붙어서 도구를 부른다."""
    params = {"name": name, "arguments": arguments, "_meta": meta}
    accept = {"accept": "application/json, text/event-stream"}
    reply = httpx.post(
        url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}, headers={**headers, **accept}, timeout=60
    )
    body = next((line[6:] for line in reply.text.splitlines() if line.startswith("data: {")), reply.text)
    result = json.loads(body)["result"]
    return ("실패 " if result.get("isError") else "") + result["content"][0]["text"]
