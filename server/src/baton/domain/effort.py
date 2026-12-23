"""모델이 답하기 전에 생각하는 정도(effort).

고를 수 있는 단계와 기본 단계가 모델마다 다르다. 그래서 정도는 늘 모델과 짝지어 다루고, 고른 단계가 그 모델에 없으면
가장 가까운 단계로 맞춘다.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, get_args

Level = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]
Effort = Literal["", Level]  # 빈 값은 고르지 않았다는 뜻이다
LEVELS: tuple[str, ...] = get_args(Level)  # 얕은 것부터. `none`은 생각하지 않고 바로 답한다


@dataclass(frozen=True)
class Efforts:
    """모델 하나가 받는 단계들과 기본 단계."""

    levels: tuple[str, ...] = ()
    default: str = ""  # 비어 있으면 모른다는 뜻이다. 고르지 않았을 때 아무것도 보내지 않고 제공자에게 맡긴다

    @classmethod
    def of(cls, levels: Iterable[str], default: str | None = "") -> Efforts:
        """제공자가 알려 준 단계에서 바톤이 아는 것만 얕은 순서로 고른다."""
        known = set(levels)
        found = tuple(level for level in LEVELS if level in known)
        return cls(found, default if default in found else "")

    def fit(self, wanted: str) -> str:
        """`wanted`에 가장 가까운 단계. 고르지 않았으면 기본 단계다.

        생각하라고 했는데 끄는 일은 없다. 두 단계가 똑같이 가까우면 기본 단계 쪽을, 기본을 모르면 깊은 쪽을 고른다.
        """
        if not wanted or wanted in self.levels:
            return wanted or self.default
        choices = self.levels if wanted == "none" else [level for level in self.levels if level != "none"]
        return min(choices, key=lambda level: (_apart(level, wanted), _apart(level, self.default or "max")), default=self.default)


def _apart(a: str, b: str) -> int:
    return abs(LEVELS.index(a) - LEVELS.index(b))
