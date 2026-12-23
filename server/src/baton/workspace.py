"""작업 폴더. 에이전트의 파일 도구가 이 밖으로 나가거나 비밀 파일을 건드리지 못하게 한다."""

from __future__ import annotations

import fnmatch
import io
import mimetypes
import os
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

IGNORED = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
SECRET_FILES = (".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519*", "*.pfx", "*.p12", "credentials*.json")
SECRET_OK = (".env.example", ".env.sample", ".env.template")
MAX_FILE = 3_000_000
SNAPSHOT = 5000  # 명령이 바꾼 파일을 찾으려고 견줘 보는 파일 수
INPUTS = "inputs"  # 사용자가 붙인 파일이 놓이는 곳
TYPES = mimetypes.MimeTypes()  # 파이썬이 아는 것만 쓴다. Windows 레지스트리의 값은 설치한 프로그램마다 다르다


class WorkspaceError(ValueError):
    """모델이나 사용자가 고칠 수 있는 문제. 글을 그대로 보여 줘도 된다."""


@dataclass(frozen=True)
class FileInfo:
    path: str
    size: int
    modified: float


def is_secret(name: str) -> bool:
    name = name.lower()
    return name not in SECRET_OK and any(fnmatch.fnmatch(name, p) for p in SECRET_FILES)


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def create(self) -> Workspace:
        self.root.mkdir(parents=True, exist_ok=True)
        return self

    def path(self, relative: str) -> Path:
        """바로 가기(symlink)를 따라간 실제 위치로 판단한다."""
        target = (self.root / (relative or ".").strip().replace("\\", "/")).resolve()
        if target != self.root and self.root not in target.parents:
            raise WorkspaceError(f"작업 폴더 밖의 경로입니다: {relative}")
        if is_secret(target.name):
            raise WorkspaceError(f"비밀값이 들어 있을 수 있는 파일은 다루지 않습니다: {relative}")
        return target

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() or "."

    def walk(self, sub: str = ".") -> Iterator[FileInfo]:
        for folder, folders, names in os.walk(self.path(sub)):
            folders[:] = sorted(f for f in folders if f not in IGNORED)
            for name in sorted(names):
                file = Path(folder) / name
                if is_secret(name) or not self._inside(file):
                    continue
                try:
                    stat = file.stat()
                except OSError:
                    continue
                yield FileInfo(self.relative(file), stat.st_size, stat.st_mtime)

    def _inside(self, file: Path) -> bool:
        return not file.is_symlink() or self.root in file.resolve().parents

    def files(self, sub: str = ".", limit: int = 1000) -> list[FileInfo]:
        found = []
        for info in self.walk(sub):
            found.append(info)
            if len(found) >= limit:
                break
        return found

    def changed_since(self, before: list[FileInfo]) -> list[tuple[FileInfo, str]]:
        """그 사이에 생기거나 바뀌거나 없어진 파일과, 어느 쪽인지(created, changed, deleted)."""
        old = {f.path: f for f in before}
        now = {f.path: f for f in self.files(limit=SNAPSHOT)}
        found = [(f, "changed" if f.path in old else "created") for f in now.values() if f != old.get(f.path)]
        return found + [(f, "deleted") for f in before if f.path not in now and not (self.root / f.path).exists()]

    def exists(self, relative: str) -> bool:
        return self.path(relative).is_file()

    def read_bytes(self, relative: str) -> bytes:
        file = self.path(relative)
        if not file.is_file():
            raise WorkspaceError(f"파일이 없습니다: {relative}")
        if file.stat().st_size > 50 * MAX_FILE:
            raise WorkspaceError(f"파일이 너무 큽니다: {relative}")
        return file.read_bytes()

    def read_text(self, relative: str) -> str:
        return to_text(self.read_bytes(relative), relative)

    def write_text(self, relative: str, content: str) -> int:
        file = self.path(relative)
        if file.is_dir():
            raise WorkspaceError(f"폴더입니다: {relative}")
        data = content.encode("utf-8")
        if len(data) > MAX_FILE:
            raise WorkspaceError(f"한 번에 쓸 수 있는 크기({MAX_FILE // 1_000_000}MB)를 넘습니다")
        file.parent.mkdir(parents=True, exist_ok=True)
        # 쓰다가 멈춰도 반쯤 쓴 파일이 남지 않게 옆에 쓰고 바꿔 끼운다
        temporary = file.with_name(f".{file.name}.part")
        temporary.write_bytes(data)
        temporary.replace(file)
        return len(data)

    def copy_in(self, source: Path, name: str) -> str:
        """사용자가 붙인 파일을 가져온다. 이름이 겹치면 번호를 붙인다."""
        clean = Path(name).name or "file"
        target = self.path(f"{INPUTS}/{clean}")
        n = 2
        while target.exists():
            target = self.path(f"{INPUTS}/{Path(clean).stem}_{n}{Path(clean).suffix}")
            n += 1
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return self.relative(target)


def media_type(name: str) -> str:
    return TYPES.guess_type(name)[0] or "application/octet-stream"


def to_text(data: bytes, name: str = "") -> str:
    """글로 읽는다. PDF는 글자만 뽑고, UTF-8이 아니면 한국어 Windows의 기본 인코딩(CP949)으로 다시 본다."""
    if name.lower().endswith(".pdf") or data[:5] == b"%PDF-":
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            pages = [page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages]
        except (PyPdfError, ValueError, KeyError) as error:
            raise WorkspaceError(f"PDF를 읽지 못했습니다: {name}") from error
        text = "\n\n".join(f"[{i}쪽]\n{t.strip()}" for i, t in enumerate(pages, 1) if t.strip())
        if not text:
            raise WorkspaceError(f"글자가 없는 PDF 입니다(스캔한 그림일 수 있음): {name}")
        return text
    if b"\x00" in data[:8000]:
        raise WorkspaceError(f"글로 읽을 수 없는 파일입니다: {name}")
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")
