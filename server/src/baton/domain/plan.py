"""계획: 총괄이 내놓는 답의 모양과, 실행하기 전에 하는 검사."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

MAX_STEPS = 12


class _Strict(BaseModel):
    """모든 칸이 필수이고 다른 칸은 없다. 제공자들의 구조화 출력(JSON Schema strict)이 요구하는 조건이다."""

    model_config = ConfigDict(extra="forbid")


class StepSpec(_Strict):
    """계획의 한 단계. 에이전트 한 명이 맡는다."""

    id: str = Field(description="짧은 영문 식별자. 예: research, build_page")
    title: str = Field(description="무엇을 하는지 한 줄로")
    role: str = Field(description="맡길 팀원의 id")
    instruction: str = Field(description="맡은 팀원이 읽을 지시. 목표, 범위, 조건, 결과의 모양")
    after: list[str] = Field(description="먼저 끝나야 하는 단계의 id. 없으면 빈 목록")
    outputs: list[str] = Field(description="만들 파일의 작업 폴더 기준 경로. 파일이 필요 없으면 빈 목록")
    done_when: str = Field(description="다 됐는지 가릴 수 있는 기준")


class Plan(_Strict):
    title: str = Field(max_length=200)
    summary: str = ""
    steps: list[StepSpec] = Field(min_length=1, max_length=MAX_STEPS)


class LeadReply(_Strict):
    """총괄의 답. 바로 답하면 `answer`, 팀이 할 일이면 `steps`를 채운다."""

    title: str = Field(description="이 작업을 나중에 알아볼 짧은 제목")
    answer: str = Field(description="바로 답할 때 쓰는 완성된 답(마크다운). 계획을 세울 때는 빈 글")
    summary: str = Field(description="계획을 한두 문장으로. 바로 답할 때는 빈 글")
    steps: list[StepSpec] = Field(description="팀이 할 단계들. 바로 답할 때는 빈 목록")


class StepCheck(_Strict):
    """단계 하나의 결과 확인."""

    problems: list[str] = Field(description="끝나는 기준에 어긋난 것으로 직접 확인한 점과 고칠 방법. 없으면 빈 목록")


class Review(_Strict):
    """전체 결과 검토."""

    accepted: bool = Field(description="사용자의 요청을 충분히 만족하면 true")
    summary: str = Field(description="무엇을 확인했고 어떤 상태인지 두세 문장으로")
    steps: list[StepSpec] = Field(description="부족해서 더 해야 할 단계. 통과면 빈 목록")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40]


def clean_path(text: str) -> str | None:
    """작업 폴더 기준 경로로 다듬는다. 밖을 가리키면 None."""
    path = PurePosixPath(text.strip().replace("\\", "/"))
    if not path.parts or path.is_absolute() or ".." in path.parts or ":" in path.parts[0]:
        return None
    return path.as_posix()


def arrange(steps: Sequence[StepSpec], roles: Collection[str], taken: Iterable[str] = ()) -> tuple[list[StepSpec], list[str]]:
    """실행할 수 있게 다듬은 단계들과, 스스로 고칠 수 없는 문제들.

    id는 겹치지 않게 바꾸고 순서는 의존 관계대로 놓는다. 문제는 모델에게 그대로 보여 주어 고치게 한다.
    """
    problems: list[str] = []
    names = _unique_ids(steps, taken)
    renamed: dict[str, str] = {}
    for step, name in zip(steps, names, strict=True):
        renamed.setdefault(step.id, name)

    fixed: list[StepSpec] = []
    for step, name in zip(steps, names, strict=True):
        after: list[str] = []
        for dep in step.after:
            target = renamed.get(dep)
            if target is None:
                problems.append(f"`{step.id}`의 after에 적힌 `{dep}` 단계가 계획에 없다")
            elif target != name and target not in after:
                after.append(target)
        outputs: list[str] = []
        for raw in step.outputs:
            path = clean_path(raw)
            if path is None:
                problems.append(f"`{step.id}`의 outputs `{raw}`는 작업 폴더 안의 상대 경로가 아니다")
            elif path not in outputs:
                outputs.append(path)
        if step.role not in roles:
            problems.append(f"`{step.id}`의 role `{step.role}`은 없는 팀원이다. 가능한 값: {', '.join(sorted(roles))}")
        fixed.append(step.model_copy(update={"id": name, "after": after, "outputs": outputs}))

    if len(fixed) > MAX_STEPS:
        problems.append(f"단계가 {len(fixed)}개다. {MAX_STEPS}개 이하로 묶어라")
    ordered, circular = _sort(fixed)
    if circular:
        problems.append(f"서로를 기다려 시작할 수 없는 단계가 있다: {', '.join(circular)}")
    else:
        problems += _clashes(ordered)
    return ordered, problems


def _unique_ids(steps: Sequence[StepSpec], taken: Iterable[str]) -> list[str]:
    used, names = set(taken), []
    for i, step in enumerate(steps, 1):
        base = slug(step.id) or f"step_{i}"
        name, n = base, 2
        while name in used:
            name, n = f"{base}_{n}", n + 1
        used.add(name)
        names.append(name)
    return names


def _sort(steps: Sequence[StepSpec]) -> tuple[list[StepSpec], list[str]]:
    """앞 단계가 먼저 오게 놓는다. 고리가 있으면 거기에 걸린 id 들을 함께 돌려준다."""
    left, ordered = list(steps), list[StepSpec]()
    done: set[str] = set()
    while left:
        ready = [s for s in left if set(s.after) <= done]
        if not ready:
            return [*ordered, *left], [s.id for s in left]
        ordered += ready
        done |= {s.id for s in ready}
        left = [s for s in left if s.id not in done]
    return ordered, []


def _clashes(ordered: Sequence[StepSpec]) -> list[str]:
    """동시에 돌 수 있는 두 단계가 같은 파일을 쓰면 서로 덮어쓴다."""
    before: dict[str, set[str]] = {}
    for step in ordered:
        before[step.id] = set(step.after).union(*(before.get(d, set()) for d in step.after)) if step.after else set()
    found = []
    for i, a in enumerate(ordered):
        for b in ordered[i + 1 :]:
            shared = set(a.outputs) & set(b.outputs)
            if shared and a.id not in before[b.id]:
                found.append(f"`{a.id}`와 `{b.id}`가 동시에 돌면서 같은 파일({', '.join(sorted(shared))})을 쓴다")
    return found


def next_steps(steps: Mapping[str, Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    """(지금 시작할 단계, 앞 단계가 실패해 건너뛸 단계). 건너뛴 단계에 딸린 단계도 함께 건너뛴다."""
    status = {key: s["status"] for key, s in steps.items()}
    skipped: list[str] = []
    changed = True
    while changed:
        changed = False
        for key, step in steps.items():
            if status[key] == "pending" and any(status.get(d) in ("failed", "skipped", "cancelled") for d in step["after"]):
                status[key] = "skipped"
                skipped.append(key)
                changed = True
    ready = [k for k, s in steps.items() if status[k] == "pending" and all(status.get(d) == "done" for d in s["after"])]
    return ready, skipped
