"""밖에서 온 글(웹 페이지, 등록한 문서)을 지시가 아니라 자료로 넘기기."""

from __future__ import annotations

import re
from xml.sax.saxutils import quoteattr


def quoted(tag: str, body: str, **about: str) -> str:
    """태그로 감싼다. 글 안에 닫는 태그를 심어 두어도 감싼 곳을 벗어나지 못한다(프롬프트 주입 방어)."""
    attributes = "".join(f" {name}={quoteattr(value)}" for name, value in about.items())
    inside = re.sub(rf"<(?=/\s*{tag}\b)", "&lt;", body, flags=re.I)
    return f"<{tag}{attributes}>\n{inside}\n</{tag}>"
