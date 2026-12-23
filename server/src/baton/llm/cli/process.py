"""CLI 프로세스 하나와 줄 단위 JSON을 주고받는다."""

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
from baton.llm.cli.errors import Cli, CliMissing


def find_cli(cli: Cli, path: str) -> str:
    found = shutil.which(path)
    if not found:
        raise CliMissing(f"`{path}`를 찾지 못했습니다. {cli.name}를 설치하거나 {cli.setting}를 정해 주세요.")
    return found


def run_once(argv: Sequence[str], timeout: float = 20) -> tuple[int, str]:
    """짧은 명령의 종료 코드와 출력. 실행하지 못했거나 답하지 않으면 코드가 -1이다."""
    try:
        done = subprocess.run(
            list(argv),
            capture_output=True,
            timeout=timeout,
            env=procs.child_env(),
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if procs.WINDOWS else 0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""
    return done.returncode, (done.stdout or done.stderr).decode("utf-8", "replace")


class CliProcess:
    def __init__(self, proc: subprocess.Popen[bytes], loop: asyncio.AbstractEventLoop):
        self._proc = proc
        self._loop = loop
        self._lines: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._errors: collections.deque[str] = collections.deque(maxlen=20)
        self._write_lock = asyncio.Lock()
        for target in (self._read_out, self._read_err):
            threading.Thread(target=target, name="baton-cli", daemon=True).start()

    @classmethod
    async def start(cls, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str] | None = None) -> CliProcess:
        await asyncio.to_thread(cwd.mkdir, parents=True, exist_ok=True)
        pipe = subprocess.PIPE
        proc = await asyncio.to_thread(procs.popen, list(argv), cwd=cwd, env=procs.child_env(env), stdin=pipe, stdout=pipe, stderr=pipe)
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

    async def send(self, message: Mapping[str, Any]) -> None:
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
