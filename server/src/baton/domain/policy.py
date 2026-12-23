"""무엇을 사람에게 물어볼지 정하는 규칙."""

from __future__ import annotations

import re
import sys
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from baton.domain.effort import Effort

Approval = Literal["all", "risky", "none"]


class RunOptions(BaseModel):
    """작업 하나를 어떻게 돌릴지. 화면의 입력창에서 고르고 DB에 함께 저장한다."""

    model_config = ConfigDict(extra="ignore")

    model: str = Field("", description="빈 값이면 기본 모델")
    effort: Effort = Field("", description="`model`이 생각하는 정도. 빈 값이면 그 모델에 정해 둔 대로")
    approval: Approval = Field("all", description="all: 계획과 위험한 일, risky: 위험한 일만, none: 되돌리기 어려운 일만 묻는다")
    max_parallel: int = Field(3, ge=1, le=8)
    budget_usd: float | None = Field(None, gt=0)
    review: bool = Field(True, description="단계마다 확인하고 끝에 전체를 검토한다")
    web: bool = True
    knowledge: bool = True
    privacy: bool = Field(True, description="개인정보와 비밀값을 모델에게 가려서 보낸다")
    grants: list[str] = Field(default_factory=list, description="이 작업에서는 다시 묻지 않기로 한 것")


@dataclass(frozen=True)
class Verdict:
    ask: bool
    reason: str = ""
    grant: str = ""  # "이 작업에서 항상 허용"을 누르면 기억할 값. 비어 있으면 그 단추를 보이지 않는다


ALLOW = Verdict(False)
RUNS = "이 PC에서 명령을 실행합니다"

WINDOWS = sys.platform == "win32"

# 작업 폴더 안에서 읽거나 옮겨 적기만 하는 명령. 폴더 밖을 가리키지 않을 때만 묻지 않는다.
# git, cargo처럼 폴더 안의 설정 파일에 적힌 다른 프로그램을 실행할 수 있는 것은 넣지 않는다.
_HARMLESS = {"cat", "cd", "cp", "diff", "echo", "grep", "head", "ls", "mkdir", "pwd", "tail", "tree", "uname", "wc", "which", "whoami"}
if WINDOWS:
    _HARMLESS |= {"copy", "dir", "fc", "findstr", "md", "more", "type", "ver", "where"}
_VERSIONED = {"git", "node", "npm", "pip", "py", "python", "python3", "uv"}
_NOWHERE = {"nul", "/dev/null"}

# 셸이 명령을 어떻게 나누는지. cmd에서는 작은따옴표가 따옴표가 아니다.
_WORD = r'(?:"[^"]*"|[^\s"&|;<>()])+' if WINDOWS else r"""(?:"[^"]*"|'[^']*'|[^\s"'&|;<>()])+"""
_TOKEN = re.compile(rf"\s+|(?P<join>&&|\|\||[&|;])|(?P<redirect>\d?>>?(?:&\d)?|<)|(?P<word>{_WORD})")
_UNSURE = re.compile(r"[\r\n^%]" if WINDOWS else r"[\r\n`$\\#]")  # 다른 말로 바뀌거나 이어질 수 있어 겉만 보고는 모르는 것
_SWITCH = re.compile(r"/-?[A-Za-z0-9?]{1,3}(?::|$)")  # cmd의 선택 사항. 예: /b, /a:d, /c:"찾을 말"
_OUTSIDE = re.compile(r"[\\/~]|[A-Za-z]:|(?:.*[\\/:])?\.\.(?:[\\/]|$)")

_DANGEROUS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(p, re.I), why)
    for p, why in (
        (
            r"\brm\s+(?:-\w*[rf]|--recursive|--force)|\b(?:rd|rmdir)\s+/s|\bdel\s+(?:/\w\s*)*/[sq]|\bRemove-Item\b.*-Recurse|\bshutil\.rmtree\b",
            "여러 파일을 한꺼번에 지웁니다",
        ),
        (r"\b(?:format|diskpart|mkfs\w*|fdisk)\b|\bdd\s+if=", "디스크를 바꿉니다"),
        (r"\b(?:shutdown|reboot|halt|Restart-Computer|Stop-Computer)\b", "컴퓨터를 끄거나 다시 시작합니다"),
        (
            r"\breg(?:\.exe)?\s+(?:add|delete|import)|\bSet-ItemProperty\b|\bschtasks\b|\bcrontab\b|\bsc(?:\.exe)?\s+(?:create|delete|config)",
            "시스템 설정을 바꿉니다",
        ),
        (r"\b(?:taskkill|kill|killall|pkill|Stop-Process)\b", "다른 프로그램을 끕니다"),
        (r"\bgit\s+push\b|\b(?:npm|yarn|pnpm|cargo)\s+publish\b|\btwine\s+upload\b|\bdocker\s+push\b", "바깥에 공개합니다"),
        (r"\bgit\s+(?:reset\s+--hard|clean\s+-\w*f|checkout\s+--)", "저장하지 않은 변경을 버립니다"),
        (
            r"\b(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)\b.*(?:\||\b(?:sh|bash|iex|Invoke-Expression)\b)",
            "인터넷에서 받은 것을 바로 실행합니다",
        ),
        (r"\b(?:sudo|runas|su)\b", "관리자 권한을 씁니다"),
        (r"\b(?:drop|truncate)\s+(?:table|database|schema)\b", "데이터베이스를 지웁니다"),
        (r"\b(?:ssh|scp|sftp|rsync|ftp)\b", "다른 컴퓨터에 접속합니다"),
    )
]


@dataclass
class _Part:
    """이어 붙인 명령 가운데 하나."""

    words: list[str]
    files: list[str]  # `>`나 `<`로 읽고 쓰는 파일

    @property
    def program(self) -> str:
        return re.split(r"[\\/]", self.words[0])[-1].lower().removesuffix(".exe")

    @property
    def harmless(self) -> bool:
        if self.program in _VERSIONED:
            return self.words[1:] in (["--version"], ["-V"], ["version"])
        return self.words[0].lower() in _HARMLESS and not any(map(_leaves, self.words[1:]))


def _leaves(word: str) -> bool:
    """작업 폴더 밖을 가리킬 수 있는 말인지. 절대 경로, 드라이브, 홈, 위 폴더."""
    if WINDOWS:
        word = _SWITCH.sub("", word, count=1) if word.startswith("/") else word
    return any(_OUTSIDE.match(part) for part in re.split("[=,;]", word))  # cmd는 쉼표와 쌍반점도 빈칸으로 본다


def _split(command: str) -> list[_Part] | None:
    """`&&`, `|`, `;`로 이은 명령을 나눈다. 셸이 어떻게 읽을지 확실하지 않으면 None."""
    if _UNSURE.search(command):
        return None
    parts, words, files = [], list[str](), list[str]()
    at, redirecting = 0, False
    while at < len(command):
        token = _TOKEN.match(command, at)
        if token is None:  # 짝이 맞지 않는 따옴표나 괄호
            return None
        at = token.end()
        if word := token["word"]:
            (files if redirecting else words).append(re.sub("[\"']" if not WINDOWS else '"', "", word))
            redirecting = False
        elif redirecting and (token["redirect"] or token["join"]):
            return None
        elif sign := token["redirect"]:
            redirecting = "&" not in sign
        elif token["join"]:
            parts.append(_Part(words, files))
            words, files = [], []
    parts.append(_Part(words, files))
    return None if redirecting or any(not p.words for p in parts) else parts


def judge_command(command: str, approval: Approval, grants: Collection[str]) -> Verdict:
    """이어 붙인 명령은 하나하나 본다. 모두 괜찮을 때만 묻지 않는다."""
    for pattern, why in _DANGEROUS:
        if pattern.search(command):
            return Verdict(True, why)  # 자동 모드여도 묻고, 항상 허용할 수도 없다
    if approval == "none":
        return ALLOW
    parts = _split(command)
    if parts is None or any(_leaves(f) and f.lower() not in _NOWHERE for p in parts for f in p.files):
        return Verdict(True, RUNS)
    left = {f"command:{p.program}" for p in parts if not p.harmless} - set(grants)
    if not left:
        return ALLOW
    grant = left.pop() if len(left) == 1 else ""
    # 원래 묻지 않는 명령이 폴더 밖을 가리켜서 묻는 것이면, 항상 허용하지 않고 볼 때마다 묻는다
    return Verdict(True, RUNS, "" if grant.removeprefix("command:") in _HARMLESS else grant)


def judge_external(tool: str, *, read_only: bool, trust: str, approval: Approval, grants: Collection[str]) -> Verdict:
    """바깥 도구(MCP). 무엇을 하는지 이 앱은 모르므로, 서버를 믿는다고 정했거나 읽기 전용일 때만 묻지 않는다."""
    if trust == "always" or approval == "none" or (trust == "readonly" and read_only) or f"tool:{tool}" in grants:
        return ALLOW
    return Verdict(True, "연결된 외부 도구를 씁니다", f"tool:{tool}")
