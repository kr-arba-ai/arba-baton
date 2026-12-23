"""제공자를 들여다본 결과: 지금 쓸 수 있는지, 어떤 모델이 있는지."""

from __future__ import annotations

from dataclasses import dataclass, field

from baton.domain.effort import Efforts


@dataclass(frozen=True)
class ModelInfo:
    """고를 수 있는 모델 하나."""

    name: str
    efforts: Efforts = field(default_factory=Efforts)
    window: int = 0  # 한 번에 읽을 수 있는 토큰 수. 0이면 모른다


@dataclass(frozen=True)
class Look:
    ready: bool
    detail: str
    models: tuple[ModelInfo, ...] = ()
