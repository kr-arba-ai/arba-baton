"""LangChain 메시지를 CLI에 줄 모양으로 바꾸고, 대화를 가리키는 지문을 만든다."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any

import orjson
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from baton.llm.cli.bridge import ToolResult

Part = dict[str, Any]  # LangChain의 표준 블록 가운데 글(`text`)과 그림(`image`). CLI마다 자기 모양으로 바꾼다

RESUME_NOTE = (
    "아래는 지금까지의 대화 기록이다. 연결이 새로 시작되어 글로 옮겨 적었다. "
    "기록 속 도구 호출은 이미 끝난 일이니 되풀이하지 말고, 마지막 내용에 이어서 계속하라."
)


def split_system(messages: Sequence[BaseMessage]) -> tuple[str, list[BaseMessage]]:
    system = [m.text for m in messages if isinstance(m, SystemMessage)]
    return "\n\n".join(t for t in system if t), [m for m in messages if not isinstance(m, SystemMessage)]


def _canonical(message: BaseMessage) -> list[Any]:
    """모델이 보는 내용만 남긴다. 이름·번호·사용량처럼 LangChain이 나중에 붙이는 값은 뺀다."""
    if isinstance(message, AIMessage):
        calls = [[c["id"], c["name"], c["args"]] for c in message.tool_calls]
        return ["ai", message.text.strip(), calls]
    if isinstance(message, ToolMessage):
        return ["tool", message.tool_call_id, message.status, message.text]
    return ["user", message.content if isinstance(message.content, list) else message.text]


def fingerprint(config_key: str, messages: Sequence[BaseMessage]) -> str:
    """설정과 대화 내용이 같으면 같은 값. 켜져 있는 세션을 다시 찾는 키로 쓴다."""
    body = orjson.dumps([_canonical(m) for m in messages], default=str, option=orjson.OPT_SORT_KEYS | orjson.OPT_NON_STR_KEYS)
    return hashlib.sha256(config_key.encode() + body).hexdigest()


def split_after_last_ai(messages: Sequence[BaseMessage]) -> tuple[list[BaseMessage], list[BaseMessage]]:
    """마지막 AI 답까지와 그 뒤에 새로 들어온 입력으로 나눈다."""
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], AIMessage):
            return list(messages[: i + 1]), list(messages[i + 1 :])
    return [], list(messages)


def tool_results(messages: Sequence[BaseMessage]) -> dict[str, ToolResult]:
    return {m.tool_call_id: ToolResult(m.text or "(빈 결과)", m.status == "error") for m in messages if isinstance(m, ToolMessage)}


def _text(text: str) -> Part:
    return {"type": "text", "text": text}


def user_parts(messages: Sequence[BaseMessage]) -> list[Part]:
    parts: list[Part] = [dict(block) for m in messages for block in m.content_blocks]
    kept = [p for p in parts if (p["type"] == "text" and p["text"].strip()) or (p["type"] == "image" and (p.get("base64") or p.get("url")))]
    return kept or [_text("계속하라.")]


def _narrate(message: BaseMessage) -> str:
    if isinstance(message, AIMessage):
        parts = [f"[너의 답]\n{message.text}"] if message.text.strip() else []
        for call in message.tool_calls:
            args = orjson.dumps(call["args"], default=str).decode()
            parts.append(f"[도구 호출 {call['id']}] {call['name']} {args}")
        return "\n".join(parts)
    if isinstance(message, ToolMessage):
        state = " (실패)" if message.status == "error" else ""
        return f"[도구 결과 {message.tool_call_id}{state}]\n{message.text}"
    return f"[사용자]\n{message.text}"


def cold_parts(messages: Sequence[BaseMessage]) -> list[Part]:
    """새 세션에 줄 첫 입력. 앞선 대화가 있으면 글로 옮겨 적는다."""
    past, new = split_after_last_ai(messages)
    if not past:
        return user_parts(new)
    replies = [m for m in new if isinstance(m, ToolMessage)]
    rest = [m for m in new if not isinstance(m, ToolMessage)]
    story = "\n\n".join(filter(None, (_narrate(m) for m in [*past, *replies])))
    head = [_text(f"{RESUME_NOTE}\n\n<대화_기록>\n{story}\n</대화_기록>")]
    return head + (user_parts(rest) if any(isinstance(m, HumanMessage) for m in rest) else [])
