"""LangSmith에도 기록 남기기(선택).

`.env`에 `LANGSMITH_TRACING=true`를 적으면 LangChain이 노드와 모델 호출의 입출력을 모두 LangSmith로 보낸다. 그래프의
상태에는 가리지 않은 값이 들어 있으므로, 밖으로 나가는 기록은 작업의 설정과 상관없이 언제나 개인정보를 가린다.
"""

from __future__ import annotations

from typing import Any

from langsmith.run_trees import get_cached_client
from langsmith.utils import tracing_is_enabled

from baton.guard.vault import Vault


def _masked(data: dict[str, Any]) -> dict[str, Any]:
    masked: dict[str, Any] = Vault().mask_all(data)
    return masked


def mask_exports() -> bool:
    """켜져 있으면 LangChain이 쓸 클라이언트를 가리는 것으로 미리 만들어 둔다. 첫 호출보다 먼저 불러야 한다."""
    enabled = bool(tracing_is_enabled())
    if enabled:
        get_cached_client(anonymizer=_masked)
    return enabled
