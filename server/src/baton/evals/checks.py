"""채점 규칙. 코드로 가릴 수 있는 것은 코드로, 뜻을 봐야 하는 것만 모델로 채점한다."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from baton.workspace import Workspace, WorkspaceError


class Contains(BaseModel):
    type: Literal["contains"]
    text: str = Field(min_length=1)


class NotContains(BaseModel):
    type: Literal["not_contains"]
    text: str = Field(min_length=1)


class Matches(BaseModel):
    type: Literal["regex"]
    pattern: str = Field(min_length=1)

    @field_validator("pattern")
    @classmethod
    def _compiles(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as error:
            raise ValueError(f"정규식이 잘못됐습니다: {error}") from error
        return value


class FileExists(BaseModel):
    type: Literal["file"]
    path: str = Field(min_length=1)
    text: str = Field("", description="적으면 이 글이 파일 안에 있어야 한다")


class Judged(BaseModel):
    type: Literal["judge"]
    criterion: str = Field(min_length=1, description="모델이 보고 판단할 기준")


Check = Annotated[Contains | NotContains | Matches | FileExists | Judged, Field(discriminator="type")]


class Judgement(BaseModel):
    """채점 결과."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(description="판단한 까닭을 한두 문장으로")
    passed: bool = Field(description="기준을 만족하면 true")


def by_code(check: Contains | NotContains | Matches | FileExists, report: str, workspace: Workspace) -> tuple[bool, str]:
    """(통과했는지, 까닭)."""
    match check:
        case Contains(text=text):
            return text in report, "답에 있음" if text in report else "답에 없음"
        case NotContains(text=text):
            return text not in report, "답에 있음" if text in report else "답에 없음"
        case Matches(pattern=pattern):
            found = re.search(pattern, report)
            return bool(found), f"찾은 것: {found.group()[:100]}" if found else "맞는 부분이 없음"
        case FileExists(path=path, text=text):
            try:
                content = workspace.read_text(path)
            except WorkspaceError as error:
                return False, str(error)
            if text and text not in content:
                return False, "파일은 있지만 그 글이 들어 있지 않음"
            return True, f"{len(content):,}자"


def judge_request(goal: str, report: str, files: list[str], criterion: str) -> str:
    listed = "\n".join(files) or "(없음)"
    return f"""아래 요청에 대한 결과가 기준을 만족하는지 채점하라. 기준에 적힌 것만 본다.

<request>
{goal}
</request>

<result>
{report}
</result>

<files>
{listed}
</files>

<criterion>
{criterion}
</criterion>"""


def summary(results: list[dict[str, Any]]) -> tuple[bool, float]:
    """(모두 통과했는지, 통과한 비율)."""
    passed = sum(r["passed"] for r in results)
    return passed == len(results), passed / len(results) if results else 1.0
