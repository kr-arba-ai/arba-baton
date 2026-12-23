"""실행 하나가 들고 다니는 것들. LangGraph의 `context_schema`로 모든 노드·미들웨어·도구에 전달된다.

체크포인트에는 저장되지 않는다. 다시 시작하면 DB와 설정에서 새로 만든다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from langchain.tools import ToolRuntime
from langgraph.config import get_stream_writer

from baton.domain.policy import RunOptions
from baton.domain.roles import Agent
from baton.guard.vault import Vault
from baton.workspace import Workspace

if TYPE_CHECKING:
    from baton.knowledge.service import Knowledge
    from baton.knowledge.shelf import Shelf
    from baton.knowledge.wiki import Wiki
    from baton.llm.registry import ModelRegistry
    from baton.runtime.approvals import Approvals
    from baton.runtime.gate import Gate
    from baton.tools.mcp import McpHub


@dataclass(frozen=True)
class Services:
    """앱에 하나씩 있는 것들."""

    models: ModelRegistry
    approvals: Approvals
    knowledge: Knowledge
    wiki: Wiki
    mcp: McpHub


@dataclass
class Meter:
    """이 작업에 쓴 돈과 한도. 모델 호출이 끝날 때마다 더한다."""

    limit: float | None = None
    cost: float = 0.0

    @property
    def over(self) -> bool:
        return self.limit is not None and self.cost >= self.limit


@dataclass(frozen=True)
class RunContext:
    run_id: str
    options: RunOptions
    agents: Mapping[str, Agent]
    workspace: Workspace
    vault: Vault
    meter: Meter
    gate: Gate
    services: Services
    model: str  # 이 작업의 기본 모델. 에이전트에 따로 정한 모델이 있으면 그것이 우선이다
    light_model: str  # 결과 확인, 요약처럼 가벼운 일에 쓰는 모델
    light_effort: str = ""  # 가벼운 일을 할 때 생각할 정도. 빈 값이면 얕게
    fallback_models: tuple[str, ...] = ()
    fallback_efforts: Mapping[str, str] = field(default_factory=dict)  # 대신 쓸 때 생각할 정도. 없으면 평소대로
    efforts: Mapping[str, str] = field(default_factory=dict)  # 설정에서 모델마다 정해 둔, 평소 생각할 정도
    wiki_rules: str = ""  # 위키 글을 어떻게 쓸지 사용자가 정해 둔 것
    shelf: Shelf | None = None  # 지식에 물을 때, 꺼내 본 조각과 그 번호
    step_id: str | None = None

    def for_step(self, step_id: str) -> RunContext:
        return replace(self, step_id=step_id)

    def effort(self, spec: str) -> str:
        """그 모델이 생각할 정도. 작업에서 고른 정도는 함께 고른 모델의 것이라 다른 모델에는 쓰지 않는다. 빈 값이면 모델의 기본이다."""
        return (self.options.effort if spec == self.model else "") or self.efforts.get(spec, "")


# 도구 함수의 `runtime` 매개변수에 붙이는 타입. 이 타입의 매개변수는 모델에게 보이지 않고 실행할 때 채워진다.
# 문맥의 자리를 비워 두면 pydantic이 None을 기대해 기록할 때마다 경고한다.
Tool = ToolRuntime[Any, Any]


def emit(kind: str, step_id: str | None = None, /, **data: Any) -> None:
    """화면과 기록으로 갈 사건을 LangGraph 스트림(custom)에 싣는다. 저장은 실행 관리자가 한다."""
    get_stream_writer()({"kind": kind, "step_id": step_id, "data": data})
