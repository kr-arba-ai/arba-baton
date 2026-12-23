"""찾아서 가릴 것: 한국 개인정보와 비밀값(키, 암호)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    label: str  # 표식에 쓰는 이름. 모델이 무엇인지 짐작할 수 있어야 한다
    pattern: re.Pattern[str]
    secret: bool = False
    group: int = 0  # 가릴 부분. 0이면 찾은 글 전체
    luhn: bool = False


@dataclass(frozen=True)
class Found:
    start: int
    end: int
    label: str
    secret: bool


def _pii(label: str, pattern: str, *, luhn: bool = False) -> Rule:
    return Rule(label, re.compile(pattern), luhn=luhn)


def _secret(pattern: str, *, label: str = "SECRET", group: int = 0) -> Rule:
    return Rule(label, re.compile(pattern), secret=True, group=group)


RULES: tuple[Rule, ...] = (
    _secret(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", label="PRIVATE_KEY"),
    _secret(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    _secret(r"\bsk-(?:ant-|proj-|svcacct-)?[A-Za-z0-9_-]{20,}"),
    _secret(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    _secret(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    _secret(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    _secret(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    _secret(r"\b[sr]k_live_[0-9A-Za-z]{16,}"),
    _secret(r"\blsv2_(?:pt|sk)_[0-9a-f]{32}_[0-9a-f]{10}\b"),
    _secret(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s:/@]+:([^\s:/@]{3,})@", group=1),
    _secret(
        r"(?i)(?:api[_-]?key|secret|token|passwd|password|pwd|비밀번호|암호)[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9_\-/+=.!@#$%^&*]{8,})",
        group=1,
    ),
    _pii("RRN", r"(?<![\d+])\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])-?[1-8]\d{6}(?!\d)"),
    _pii("CARD", r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)", luhn=True),
    _pii(
        "PHONE",
        r"(?<!\d)(?:(?:\+82|0082|82(?=[-. ]))[-. ]?0?1[016789]|01[016789]|0(?:2|[3-6]\d|70))[-. ]?\d{3,4}[-. ]?\d{4}(?!\d)",
    ),
    _pii("EMAIL", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    _pii("BIZ_NO", r"(?<!\d)\d{3}-\d{2}-\d{5}(?!\d)"),
)

# 누구의 것도 아닌 예시 값. 가리면 "전화번호 검사 함수를 만들어 줘" 같은 일이 엉뚱해진다.
_EXAMPLE = re.compile(
    r"(?:010|\+?82[-. ]?0?10)[-. ]?(?:1234[-. ]?5678|0000[-. ]?0000)|.+@(?:[\w-]+\.)*example\.(?:com|org|net)|noreply@.+",
    re.I,
)
_PLACEHOLDER = re.compile(r"(?i)^(?:your|my|xxx|changeme|example|placeholder|password|\*+|\.+|<|\$|%|\{)")


def _luhn(text: str) -> bool:
    digits = [int(c) for c in text if c.isdigit()]
    odd, even = digits[-1::-2], digits[-2::-2]
    return 13 <= len(digits) <= 19 and (sum(odd) + sum(sum(divmod(2 * d, 10)) for d in even)) % 10 == 0


def find(text: str) -> Iterator[Found]:
    """겹치지 않게 앞에서부터. 같은 자리면 먼저 적은 규칙이 이긴다."""
    hits = []
    for order, rule in enumerate(RULES):
        for m in rule.pattern.finditer(text):
            value = m.group(rule.group)
            if rule.luhn and not _luhn(value):
                continue
            if _EXAMPLE.fullmatch(value) or (rule.group and _PLACEHOLDER.match(value)):
                continue
            start, end = m.span(rule.group)
            hits.append((start, order, Found(start, end, rule.label, rule.secret)))
    pos = 0
    for start, _, found in sorted(hits, key=lambda h: h[:2]):
        if start >= pos:
            yield found
            pos = found.end
