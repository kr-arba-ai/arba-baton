"""그래프가 들고 다니는 상태. 체크포인트에 저장되므로 평범한 값과 메시지만 담는다."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

Step = dict[str, Any]  # StepSpec의 칸 + turn, status, attempt, output, error, problems


def merge_steps(old: Mapping[str, Step], new: Mapping[str, Step]) -> dict[str, Step]:
    """단계별로, 칸별로 합친다. 동시에 끝난 단계들이 저마다 자기 것만 돌려주어도 서로 지우지 않는다."""
    return {**old, **{key: {**old.get(key, {}), **value} for key, value in new.items()}}


def latest(_: str, new: str) -> str:
    return new


Steps = Annotated[dict[str, Step], merge_steps]
Phase = Annotated[str, latest]


class State(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]  # 사용자와 총괄의 대화. 이어서 보낸 요청도 여기에 쌓인다
    turn: int  # 몇 번째 요청인가
    brief: str  # 모든 에이전트가 함께 볼 배경
    draft: dict[str, Any]  # 총괄이 내놓은 계획(아직 확인 전)
    tries: int  # 실행할 수 있는 계획이 나올 때까지 세워 본 횟수
    feedback: str  # 계획을 고칠 이유. 비어 있으면 계획대로 간다
    refused: int  # 이번 요청에서 사용자가 계획을 되돌려 보낸 횟수
    steps: Steps
    rounds: int  # 이번 요청에서 전체 검토를 한 횟수
    review: str
    report: str
    phase: Phase  # 마지막으로 끝난 노드. 체크포인트에서 새 작업을 갈라 낼 때 어디서 이어 갈지 알려 준다


class StepInput(TypedDict):
    """단계 하나에 건네는 것(`Send`)."""

    step: Step
    request: str
    brief: str
    outline: str  # 전체 계획
    earlier: list[Step]  # 먼저 끝난 단계들


class StepState(StepInput, total=False):
    messages: list[AnyMessage]  # 이 단계를 맡은 에이전트의 대화
    attempt: int
    problems: list[str]  # 확인에서 나온 고칠 점
    steps: Steps
    phase: Phase


class StepOutput(TypedDict):
    steps: Steps
    phase: Phase
