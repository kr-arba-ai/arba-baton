"""작업 폴더에서 명령을 실행하는 도구. 실행 전 승인은 승인 미들웨어가 맡는다."""

import asyncio

from langchain.tools import tool

from baton import procs
from baton.context import RunContext, Tool, emit
from baton.workspace import SNAPSHOT

SHELL = "Windows cmd.exe" if procs.WINDOWS else "/bin/sh"


@tool(
    "run_command",
    description=(
        f"작업 폴더에서 명령을 실행하고 출력과 종료 코드를 돌려준다. 셸은 {SHELL}이다. "
        "키보드 입력을 기다리는 명령이나 끝나지 않는 서버는 실행할 수 없다. 사용자의 승인이 필요할 수 있다."
    ),
)
async def run_command(command: str, runtime: Tool, timeout_seconds: int = 120) -> str:
    context: RunContext = runtime.context
    workspace = context.workspace
    before = await asyncio.to_thread(workspace.files, limit=SNAPSHOT)
    result = await procs.run_shell(command, cwd=workspace.root, timeout=min(max(timeout_seconds, 1), 900))
    changed = await asyncio.to_thread(workspace.changed_since, before)
    for info, action in changed[:30]:
        emit("file", context.step_id, path=info.path, size=info.size, action=action)
    head = f"[{timeout_seconds}초를 넘겨 멈췄다]" if result.timed_out else f"[종료 코드 {result.code}]"
    names = [info.path + (" (지움)" if action == "deleted" else "") for info, action in changed[:30]]
    tail = f"\n[바뀐 파일: {', '.join(names)}]" if names else ""
    return f"{head}\n{result.output.strip() or '(출력 없음)'}{tail}"
