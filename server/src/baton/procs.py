"""하위 프로세스 도우미: 비밀값을 뺀 환경, 서버가 죽으면 함께 끝나는 자식, 자손까지 끝내기.

Windows에서 psycopg 비동기 연결은 SelectorEventLoop를 요구하는데, 그 루프는 asyncio 하위 프로세스를 지원하지 않는다.
그래서 `subprocess.Popen`과 스레드를 쓴다. 운영체제와 상관없이 같은 코드로 돈다.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

WINDOWS = sys.platform == "win32"

HIDDEN_ENV = re.compile(
    r"(_API_KEY|_TOKEN|_SECRET|_SECRET_KEY|_ACCESS_KEY|PASSWORD|DATABASE_URL)$|^(CLAUDECODE|CLAUDE_CODE_.*|CLAUDE_AGENT_.*)$",
    re.I,
)


def child_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """키·비밀번호로 보이는 환경변수를 뺀 환경. 에이전트가 실행한 명령이 비밀값을 읽지 못하게 한다."""
    env = {k: v for k, v in os.environ.items() if not HIDDEN_ENV.search(k)}
    env.pop("VIRTUAL_ENV", None)
    return {**env, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", **(extra or {})}


PACKAGES = ("numpy", "pandas", "matplotlib", "openpyxl", "PIL", "requests", "bs4", "playwright", "pytest")


@lru_cache
def programs() -> str:
    """명령으로 쓸 수 있는 프로그램. 단계마다 에이전트가 새로 알아보지 않게 미리 알려 준다."""
    look = "import sys, importlib.util as u; print(sys.version.split()[0], *[p for p in sys.argv[1:] if u.find_spec(p)])"
    found = []
    for name in ("python", "python3"):
        if seen := _ask([name, "-c", look, *PACKAGES]):
            version, *packages = seen.split()
            has = f"표준 라이브러리 밖의 패키지는 {', '.join(packages)}" if packages else "표준 라이브러리만 있다"
            found.append(f"`{name}` {version} ({has})")
            break
    found += [f"`{name}` {number[0]}" for name in ("node", "git", "uv") if (number := re.findall(r"\d[\w.]*", _ask([name, "--version"])))]
    return f"명령으로 쓸 수 있는 프로그램: {', '.join(found)}" if found else "명령으로 쓸 수 있는 프로그램: 셸 기본 명령만"


def _ask(argv: list[str]) -> str:
    """짧은 명령의 출력. 프로그램이 없거나 답하지 않으면 빈 글."""
    path = shutil.which(argv[0])
    if not path:
        return ""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        done = subprocess.run([path, *argv[1:]], capture_output=True, timeout=10, env=child_env(), creationflags=flags, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode("utf-8", "replace").strip() if done.returncode == 0 else ""


@lru_cache
def _job() -> int | None:
    """Windows 작업 개체. 이 서버가 어떤 이유로든 끝나면 운영체제가 자식들을 함께 끝낸다."""
    if not WINDOWS:
        return None

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", ctypes.c_uint32),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_uint32),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.c_uint32),
            ("SchedulingClass", ctypes.c_uint32),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("Basic", Basic),
            ("Io", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    handle = kernel.CreateJobObjectW(None, None)
    info = Extended()
    info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = kernel.SetInformationJobObject(ctypes.c_void_p(handle), 9, ctypes.byref(info), ctypes.sizeof(info))
    return handle if ok else None


def _adopt(proc: subprocess.Popen[bytes]) -> None:
    handle = _job()
    if handle:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.AssignProcessToJobObject(ctypes.c_void_p(handle), ctypes.c_void_p(int(proc._handle)))  # type: ignore[attr-defined]


def popen(argv: Sequence[str] | str, *, cwd: Path, env: Mapping[str, str] | None = None, **kwargs: Any) -> subprocess.Popen[bytes]:
    if WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(argv, cwd=cwd, env=dict(env or child_env()), **kwargs)
    _adopt(proc)
    return proc


def kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """자손까지 끝낸다. 이미 끝났으면 아무 일도 하지 않는다."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":  # 타입 검사기는 이 모양만 알아본다
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(5)
    if proc.poll() is None:
        proc.kill()


@dataclass(frozen=True)
class CommandResult:
    code: int | None
    output: str
    timed_out: bool
    truncated: bool


def _shell_argv(command: str) -> Sequence[str] | str:
    if WINDOWS:
        # /s와 바깥 따옴표를 쓰면 cmd가 안쪽 따옴표를 건드리지 않는다.
        return f'cmd.exe /d /s /c "chcp 65001>nul & {command}"'
    return ["/bin/sh", "-c", command]


async def run_shell(command: str, *, cwd: Path, timeout: float, limit: int = 60_000, env: Mapping[str, str] | None = None) -> CommandResult:
    """명령을 끝까지 돌리고 출력(표준 출력과 오류를 합친 것)을 돌려준다. 길면 앞뒤만 남긴다."""
    # cmd는 프로그램을 지금 폴더에서 먼저 찾는다. 작업 폴더에 만들어진 python.bat이 python 대신 돌지 않게 한다.
    env = {"NoDefaultCurrentDirectoryInExePath": "1", **(env or {})}
    loop = asyncio.get_running_loop()
    done = asyncio.Event()
    head, tail, size = bytearray(), bytearray(), 0

    proc = await asyncio.to_thread(
        popen, _shell_argv(command), cwd=cwd, env=child_env(env), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )

    def pump() -> None:
        nonlocal size
        assert proc.stdout is not None
        while block := proc.stdout.read1(65536):  # type: ignore[attr-defined]
            size += len(block)
            room = limit // 2 - len(head)
            if room > 0:
                head.extend(block[:room])
                block = block[room:]
            tail.extend(block)
            if len(tail) > limit // 2:
                del tail[: len(tail) - limit // 2]
        proc.wait()
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(done.set)

    threading.Thread(target=pump, name="baton-command", daemon=True).start()
    timed_out = False
    try:
        await asyncio.wait_for(done.wait(), timeout)
    except TimeoutError:
        timed_out = True
    finally:
        if proc.poll() is None:
            await asyncio.shield(asyncio.to_thread(kill_tree, proc))
    if timed_out:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(done.wait(), 5)
    truncated = size > len(head) + len(tail)
    gap = f"\n… 가운데 {size - len(head) - len(tail):,}바이트 줄임 …\n".encode() if truncated else b""
    text = (bytes(head) + gap + bytes(tail)).decode("utf-8", "replace").replace("\r\n", "\n")
    return CommandResult(None if timed_out else proc.returncode, text, timed_out, truncated)
