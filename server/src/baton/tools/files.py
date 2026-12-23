"""작업 폴더의 파일을 다루는 도구."""

import asyncio
import re
from pathlib import PurePosixPath

from langchain.tools import tool
from langchain_core.tools import ToolException

from baton.context import RunContext, Tool, emit
from baton.workspace import WorkspaceError

MAX_CHARS = 60_000


def _size(n: int) -> str:
    return f"{n:,}B" if n < 1024 else f"{n / 1024:,.1f}KB" if n < 1024**2 else f"{n / 1024**2:,.1f}MB"


@tool(parse_docstring=True)
async def list_files(runtime: Tool, path: str = ".") -> str:
    """작업 폴더의 파일 목록을 크기와 함께 보여 준다. 하위 폴더까지 모두 나온다.

    Args:
        path: 볼 폴더. 작업 폴더 기준 경로
    """
    context: RunContext = runtime.context
    try:
        files = await asyncio.to_thread(context.workspace.files, path, 400)
    except WorkspaceError as error:
        raise ToolException(str(error)) from error
    if not files:
        return "비어 있다"
    more = "\n… 더 있음(400개까지만 보여 준다)" if len(files) == 400 else ""
    return "\n".join(f"{f.path} ({_size(f.size)})" for f in files) + more


@tool(parse_docstring=True)
async def read_file(runtime: Tool, path: str, start_line: int = 1, max_lines: int = 1500) -> str:
    """파일을 글로 읽는다. PDF는 글자만 뽑아 준다. 길면 start_line을 바꿔 나눠 읽는다.

    Args:
        path: 읽을 파일. 작업 폴더 기준 경로
        start_line: 읽기 시작할 줄(1부터)
        max_lines: 읽을 줄 수
    """
    context: RunContext = runtime.context
    try:
        text = await asyncio.to_thread(context.workspace.read_text, path)
    except WorkspaceError as error:
        raise ToolException(str(error)) from error
    lines = text.replace("\r\n", "\n").splitlines(keepends=True)
    start = max(start_line, 1) - 1
    chunk = "".join(lines[start : start + max(max_lines, 1)])
    end = min(start + max(max_lines, 1), len(lines))
    if len(chunk) > MAX_CHARS:
        chunk = chunk[:MAX_CHARS]
        end = start + chunk.count("\n")
    if start == 0 and end >= len(lines):
        return chunk or "(빈 파일)"
    return f"[{path}: 전체 {len(lines)}줄 중 {start + 1}~{end}줄]\n{chunk}"


@tool(parse_docstring=True)
async def search_files(runtime: Tool, pattern: str, path: str = ".", files: str = "*") -> str:
    """파일 내용에서 정규식에 맞는 줄을 찾는다.

    Args:
        pattern: 찾을 정규식. 대소문자를 가리지 않는다
        path: 찾을 폴더. 작업 폴더 기준 경로
        files: 볼 파일 이름 모양. 예: *.py
    """
    try:
        wanted = re.compile(pattern, re.I)
    except re.error as error:
        raise ToolException(f"정규식이 잘못됐습니다: {error}") from error
    context: RunContext = runtime.context
    workspace = context.workspace

    def search() -> list[str]:
        found: list[str] = []
        for info in workspace.walk(path):
            if not PurePosixPath(info.path).match(files) or info.size > 2_000_000:
                continue
            try:
                text = workspace.read_text(info.path)
            except (WorkspaceError, OSError):
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if wanted.search(line):
                    found.append(f"{info.path}:{n}: {line.strip()[:300]}")
                    if len(found) >= 200:
                        return found
        return found

    try:
        found = await asyncio.to_thread(search)
    except WorkspaceError as error:
        raise ToolException(str(error)) from error
    return "\n".join(found) or "찾은 것이 없다"


@tool(parse_docstring=True)
async def write_file(runtime: Tool, path: str, content: str) -> str:
    """파일을 새로 쓰거나 통째로 바꾼다. 필요한 폴더는 알아서 만든다.

    Args:
        path: 쓸 파일. 작업 폴더 기준 경로
        content: 파일의 전체 내용
    """
    context: RunContext = runtime.context
    try:
        existed = await asyncio.to_thread(context.workspace.exists, path)
        size = await asyncio.to_thread(context.workspace.write_text, path, content)
        name = context.workspace.relative(context.workspace.path(path))
    except WorkspaceError as error:
        raise ToolException(str(error)) from error
    emit("file", context.step_id, path=name, size=size, action="changed" if existed else "created")
    return f"{name}에 {content.count(chr(10)) + 1}줄을 썼다"


@tool(parse_docstring=True)
async def edit_file(runtime: Tool, path: str, old: str, new: str, replace_all: bool = False) -> str:
    """파일의 일부를 바꾼다. old는 파일에 있는 글과 띄어쓰기까지 똑같아야 하고, 한 곳에만 있어야 한다.

    Args:
        path: 고칠 파일. 작업 폴더 기준 경로
        old: 바꿀 글
        new: 새 글
        replace_all: 여러 곳에 있으면 모두 바꾼다
    """
    context: RunContext = runtime.context

    def edit() -> tuple[int, int]:
        text = context.workspace.read_text(path)
        # Windows 줄바꿈으로 저장된 파일도 모델이 본 모양(\n)으로 찾을 수 있게 한다
        crlf = "\r\n" in text
        body = text.replace("\r\n", "\n")
        count = body.count(old.replace("\r\n", "\n")) if old else 0
        if count == 0:
            raise WorkspaceError("바꿀 글(old)을 파일에서 찾지 못했습니다. 파일을 다시 읽고 똑같이 적으세요")
        if count > 1 and not replace_all:
            raise WorkspaceError(f"바꿀 글(old)이 {count}곳에 있습니다. 앞뒤 줄을 더 넣어 한 곳만 가리키거나 replace_all을 쓰세요")
        body = body.replace(old.replace("\r\n", "\n"), new.replace("\r\n", "\n"))
        return count, context.workspace.write_text(path, body.replace("\n", "\r\n") if crlf else body)

    try:
        count, size = await asyncio.to_thread(edit)
        name = context.workspace.relative(context.workspace.path(path))
    except WorkspaceError as error:
        raise ToolException(str(error)) from error
    emit("file", context.step_id, path=name, size=size, action="changed")
    return f"{name}에서 {count}곳을 바꿨다"
