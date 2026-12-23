"""`claude -p` 프로세스 하나와 줄 단위 JSON을 주고받는다."""

from __future__ import annotations

import asyncio
import collections
import contextlib
import shutil
import subprocess
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import orjson

from baton import procs
from baton.llm.claude_code.errors import ClaudeCodeMissing

# 이 앱의 도구만, 이 앱의 지시만 쓰게 하는 설정. 사용자의 CLAUDE.md·메모리·플러그인·훅은 읽지 않는다.
CLI_ENV = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "CLAUDE_CODE_ENABLE_FINE_GRAINED_TOOL_STREAMING": "1",  # 긴 도구 인자도 쓰는 대로 받는다
    "ENABLE_TOOL_SEARCH": "false",  # 도구 설명을 처음부터 모두 준다
    "MCP_CONNECTION_NONBLOCKING": "0",  # 도구 서버가 붙은 뒤에 첫 답을 시작한다
    "CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT": "0",  # 사람의 승인을 오래 기다릴 수 있다
    "CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS": "0",
    "MAX_MCP_OUTPUT_TOKENS": "200000",
}


def find_cli(path: str) -> str:
    found = shutil.which(path)
    if not found:
        raise ClaudeCodeMissing(f"`{path}`를 찾지 못했습니다. Claude Code를 설치하거나 BATON_CLAUDE_PATH를 정해 주세요.")
    return found


class CliProcess:
    def __init__(self, proc: subprocess.Popen[bytes], loop: asyncio.AbstractEventLoop):
        self._proc = proc
        self._loop = loop
        self._lines: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._errors: collections.deque[str] = collections.deque(maxlen=20)
        self._write_lock = asyncio.Lock()
        for target in (self._read_out, self._read_err):
            threading.Thread(target=target, name="baton-claude", daemon=True).start()

    @classmethod
    async def start(cls, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str] | None = None) -> CliProcess:
        await asyncio.to_thread(cwd.mkdir, parents=True, exist_ok=True)
        pipe = subprocess.PIPE
        proc = await asyncio.to_thread(
            procs.popen, list(argv), cwd=cwd, env=procs.child_env({**CLI_ENV, **(env or {})}), stdin=pipe, stdout=pipe, stderr=pipe
        )
        return cls(proc, asyncio.get_running_loop())

    def _push(self, line: bytes | None) -> None:
        with contextlib.suppress(RuntimeError):  # 이벤트 루프가 이미 닫힌 뒤
            self._loop.call_soon_threadsafe(self._lines.put_nowait, line)

    def _read_out(self) -> None:
        assert self._proc.stdout is not None
        with contextlib.suppress(ValueError, OSError):
            for line in self._proc.stdout:
                self._push(line)
        self._push(None)

    def _read_err(self) -> None:
        assert self._proc.stderr is not None
        with contextlib.suppress(ValueError, OSError):
            for line in self._proc.stderr:
                self._errors.append(line.decode("utf-8", "replace").rstrip())

    @property
    def alive(self) -> bool:
        return self._proc.poll() is None

    @property
    def stderr(self) -> str:
        return "\n".join(line for line in self._errors if line and "unrecognized_model" not in line)

    async def send(self, message: dict[str, Any]) -> None:
        data = orjson.dumps(message) + b"\n"

        def write() -> None:
            assert self._proc.stdin is not None
            self._proc.stdin.write(data)
            self._proc.stdin.flush()

        async with self._write_lock:
            await asyncio.to_thread(write)

    async def read(self) -> dict[str, Any] | None:
        """다음 메시지. 프로세스가 끝났으면 None."""
        while (line := await self._lines.get()) is not None:
            with contextlib.suppress(orjson.JSONDecodeError):
                message = orjson.loads(line)
                if isinstance(message, dict):
                    return message
        self._lines.put_nowait(None)  # 다시 읽어도 끝으로 보이게
        return None

    async def close(self) -> None:
        def stop() -> None:
            with contextlib.suppress(OSError, ValueError):
                if self._proc.stdin:
                    self._proc.stdin.close()
            try:
                self._proc.wait(1.0)
            except subprocess.TimeoutExpired:
                procs.kill_tree(self._proc)

        await asyncio.shield(asyncio.to_thread(stop))
