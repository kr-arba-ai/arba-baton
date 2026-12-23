"""되돌릴 수 있는 가림.

모델에게는 `[PHONE_1]` 같은 표식만 보내고, 작업 폴더의 파일과 화면에서는 원래 값으로 되돌린다.
그래서 "내 연락처를 넣어 이력서를 만들어 줘" 같은 일도 연락처를 밖에 보내지 않고 할 수 있다.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from baton.guard.rules import find

MARK = re.compile(r"\[[A-Z]+(?:_[A-Z]+)*_\d+\]")
_PARTIAL = re.compile(r"\[[A-Z0-9_]{0,24}$")


class Vault:
    """작업 하나의 표식 목록. 같은 값은 늘 같은 표식이 된다."""

    def __init__(
        self,
        marks: Mapping[str, str] | None = None,
        *,
        enabled: bool = True,
        store: Callable[[dict[str, str]], Awaitable[None]] | None = None,
    ):
        self.marks: dict[str, str] = dict(marks or {})  # 표식 → 원래 값
        self.enabled = enabled
        self._values = {value: mark for mark, value in self.marks.items()}
        self._store = store
        self._stored = len(self.marks)
        self._seen: dict[str, str] = {}

    async def save(self) -> None:
        """새 표식을 남긴다. 모델에게 보내기 전에 불러야 서버가 죽었다 살아나도 표식의 뜻을 안다."""
        if self._store and len(self.marks) > self._stored:
            await self._store(self.marks)
            self._stored = len(self.marks)

    def mask(self, text: str) -> str:
        """대화는 매번 처음부터 다시 보내므로, 한 번 본 글은 결과를 기억해 둔다."""
        if not self.enabled or not text:
            return text
        if text not in self._seen:
            self._seen[text] = self._mask(text)
        return self._seen[text]

    def _mask(self, text: str) -> str:
        out, pos = [], 0
        for hit in find(text):
            value = text[hit.start : hit.end]
            if value not in self._values:
                n = 1 + sum(1 for m in self.marks if m.startswith(f"[{hit.label}_"))
                mark = f"[{hit.label}_{n}]"
                self.marks[mark], self._values[value] = value, mark
            out += [text[pos : hit.start], self._values[value]]
            pos = hit.end
        return "".join(out) + text[pos:]

    def unmask(self, text: str) -> str:
        if not self.marks or "[" not in text:
            return text
        return MARK.sub(lambda m: self.marks.get(m.group(), m.group()), text)

    def mask_all(self, value: Any) -> Any:
        return _walk(value, self.mask)

    def unmask_all(self, value: Any) -> Any:
        return _walk(value, self.unmask) if self.marks else value


class StreamUnmasker:
    """조각으로 오는 글을 되돌린다. 표식이 두 조각에 걸쳐 올 수 있어 끝부분을 잠깐 붙잡아 둔다."""

    def __init__(self, vault: Vault):
        self._vault, self._held = vault, ""

    def feed(self, text: str) -> str:
        text = self._held + text
        cut = _PARTIAL.search(text) if self._vault.marks else None
        self._held = text[cut.start() :] if cut else ""
        return self._vault.unmask(text[: cut.start()] if cut else text)

    def flush(self) -> str:
        text, self._held = self._held, ""
        return self._vault.unmask(text)


def _walk(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, dict):
        return {k: _walk(v, change) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_walk(v, change) for v in value]
    return value
