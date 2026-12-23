"""데모 모델의 각본. 받은 메시지를 보고 지금이 어느 장면인지 알아내 대사를 고른다."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from baton.llm.demo import library


@dataclass(frozen=True)
class Turn:
    """모델의 답 한 번: 글, 정해진 형식(JSON), 도구 호출."""

    text: str = ""
    data: dict[str, Any] | None = None
    tools: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


NOTES, PAGE, GUIDE = "notes/요구사항.md", "index.html", "안내문.md"

ABOUT = """저는 **데모 모델**입니다. 정해진 각본대로 답하지만, 계획 승인, 도구 실행, 확인, 체크포인트, 기록은 모두 실제로 동작합니다.

- 홈에서 `점심 투표 페이지`를 부탁하면 팀이 나눠 일하는 모습을 볼 수 있습니다.
- 진짜 모델을 쓰려면 **설정**에서 연결 상태를 확인하고 입력창에서 모델을 고르세요."""

PLAN: dict[str, Any] = {
    "title": "점심 메뉴 투표 페이지와 안내문",
    "answer": "",
    "summary": "필요한 것을 먼저 정리한 뒤, 투표 페이지와 안내문을 동시에 만듭니다.",
    "steps": [
        {
            "id": "survey",
            "title": "투표에 필요한 것 정리하기",
            "role": "researcher",
            "instruction": "투표 페이지에 들어갈 항목과 규칙을 정리한다. 마감 시간은 사용자에게 물어서 정한다.",
            "after": [],
            "outputs": [NOTES],
            "done_when": "메뉴 후보, 투표 규칙, 마감 시간이 적혀 있다",
        },
        {
            "id": "page",
            "title": "투표 페이지 만들기",
            "role": "developer",
            "instruction": "정리한 내용대로 파일 하나로 열리는 투표 페이지를 만든다. 메뉴를 누르면 표가 올라가고 결과가 막대로 보여야 한다.",
            "after": ["survey"],
            "outputs": [PAGE],
            "done_when": "브라우저에서 열려 투표할 수 있고 HTML 문법에 문제가 없다",
        },
        {
            "id": "guide",
            "title": "사용 안내문 쓰기",
            "role": "writer",
            "instruction": "팀원들에게 보낼 안내문을 쓴다. 여는 방법, 투표 방법, 마감 시간을 넣는다.",
            "after": ["survey"],
            "outputs": [GUIDE],
            "done_when": "여는 방법, 투표 방법, 마감 시간이 모두 적혀 있다",
        },
    ],
}

SYNTAX_CHECK = "python -c \"import html.parser, pathlib; html.parser.HTMLParser().feed(pathlib.Path('index.html').read_text('utf-8')); print('HTML 확인 완료')\""


def answer(messages: Sequence[BaseMessage], schema: str) -> Turn:
    last = messages[-1].text
    if schema == "LeadReply":
        return _lead(messages)
    if schema == "StepCheck":
        return _check(last)
    if schema == "Review":
        summary = "계획한 파일이 모두 만들어졌고 마감 시간이 서로 같습니다. 요청한 것을 만족합니다."
        return Turn(data={"accepted": True, "summary": summary, "steps": []})
    if schema == "Judgement":
        return Turn(data={"passed": False, "reason": "데모 모델은 채점하지 못합니다. 진짜 모델로 돌려 보세요"})
    if schema == "WikiPlan":
        return Turn(data=library.plan(last))
    if schema == "WikiPage":
        return Turn(data=library.page(last))
    if "<found>" in last:
        return Turn(library.reply(last))
    if "<your_step>" not in "".join(m.text for m in messages if isinstance(m, HumanMessage)):
        return Turn(_report(last))
    return _step(messages)


def _lead(messages: Sequence[BaseMessage]) -> Turn:
    first, *more = [m.text for m in messages if isinstance(m, HumanMessage)]
    sent_back = more[-1].split("고칠 점:", 1)[-1] if more and "고칠 점:" in more[-1] else ""
    if len(more) == bool(sent_back) and re.search(r"투표|점심|페이지|데모|demo", first.split("</background>")[-1], re.I):
        return Turn(data=_replan(sent_back) if sent_back else PLAN)
    return Turn(data={"title": "데모 모델 소개", "answer": ABOUT, "summary": "", "steps": []})


def _replan(feedback: str) -> dict[str, Any]:
    """되돌려 보낸 계획. 안내문을 빼 달라는 말만 알아듣는다."""
    if re.search(r"안내문.*(빼|없|필요|말고)", feedback):
        steps = [s for s in PLAN["steps"] if s["id"] != "guide"]
        return PLAN | {"title": "점심 메뉴 투표 페이지", "summary": "안내문은 빼고 투표 페이지만 만듭니다.", "steps": steps}
    summary = "데모 모델은 정해진 계획만 알아서 같은 계획을 다시 가져왔습니다. ‘안내문은 빼 줘’는 알아듣습니다."
    return PLAN | {"summary": summary}


def _check(request: str) -> Turn:
    missing = "마감 시간이 모두" in request and "마감" not in request.split("<file", 1)[-1]
    problems = [f"`{GUIDE}`에 마감 시간이 적혀 있지 않다. 요구사항에 정한 시간을 넣어야 한다"] if missing else []
    return Turn(data={"problems": problems})


def _step(messages: Sequence[BaseMessage]) -> Turn:
    """단계 안에서 몇 번째 답인지에 따라 정해진 일을 한다."""
    task = next(m.text for m in messages if isinstance(m, HumanMessage)).split("<your_step>")[-1]
    found = re.search(r"단계: \[(\w+?)(?:_\d+)?\]", task)
    scenes = SCENES.get(found.group(1) if found else "", [_nothing])
    n = sum(isinstance(m, AIMessage) for m in messages)
    return scenes[min(n, len(scenes) - 1)](messages)


def _deadline(messages: Sequence[BaseMessage]) -> str:
    """사용자가 고른 마감 시간. 답이나 요구사항 파일에서 읽는다."""
    for message in messages:
        told = isinstance(message, ToolMessage) and message.name in ("ask_user", "read_file")
        if told and (time := re.search(r"\d{1,2}:\d{2}", message.text)):
            return time.group()
    return "11:30"


def _nothing(_: Sequence[BaseMessage]) -> Turn:
    return Turn("데모 모델은 정해진 단계만 할 수 있습니다. 진짜 모델을 고르면 이 단계를 실제로 합니다.")


def _report(request: str) -> str:
    time = re.search(r"마감(?: 시간)?[은:]? *(\d{1,2}:\d{2})", request)
    guide = f"""
- **`{GUIDE}`**: 여는 방법과 투표 방법, 마감 시간({time.group(1) if time else "11:30"})을 담았습니다. 그대로 복사해 보내면 됩니다."""
    with_guide = '<step id="guide"' in request
    return f"""점심 메뉴 투표 페이지{"와 팀에 보낼 안내문을" if with_guide else "를"} 만들었습니다.

- **`{PAGE}`**: 파일을 열면 바로 투표할 수 있습니다. 메뉴를 누르면 표가 올라가고 결과가 막대로 보입니다. 표는 그 브라우저에만 저장됩니다.{guide if with_guide else ""}

여러 사람의 표를 한곳에 모으려면 서버가 필요합니다. 지금 페이지는 한 화면을 돌려 가며 누르는 용도입니다."""


@lru_cache
def _page() -> str:
    return (files("baton.llm.demo") / "page.html").read_text("utf-8")


SCENES: dict[str, list[Callable[[Sequence[BaseMessage]], Turn]]] = {
    "survey": [
        lambda _: Turn(
            "작업 폴더에 참고할 것이 있는지 보고, 마감 시간을 여쭤보겠습니다.",
            tools=[
                ("list_files", {}),
                ("ask_user", {"question": "투표 마감 시간은 언제로 할까요?", "choices": ["11:00", "11:30", "12:00"]}),
            ],
        ),
        lambda m: Turn(
            tools=[
                (
                    "write_file",
                    {
                        "path": NOTES,
                        "content": f"""# 점심 투표 요구사항

- 메뉴 후보: 김치찌개, 쌀국수, 비빔밥, 샌드위치
- 규칙: 한 사람이 한 표. 다시 누르면 다른 메뉴로 바꿀 수 있다
- 마감 시간: {_deadline(m)}
- 결과: 투표하는 동안에도 모두에게 막대로 보인다
""",
                    },
                )
            ]
        ),
        lambda m: Turn(
            f"투표에 필요한 것을 `{NOTES}`에 정리했습니다. 메뉴 후보는 네 가지, 한 사람이 한 표이고, 마감 시간은 {_deadline(m)}입니다."
        ),
    ],
    "page": [
        lambda _: Turn("정리한 요구사항부터 읽겠습니다.", tools=[("read_file", {"path": NOTES})]),
        lambda m: Turn(tools=[("write_file", {"path": PAGE, "content": _page().replace("{{deadline}}", _deadline(m))})]),
        lambda _: Turn("문법에 문제가 없는지 확인하겠습니다.", tools=[("run_command", {"command": SYNTAX_CHECK})]),
        lambda m: Turn(
            f"투표 페이지를 `{PAGE}`에 만들었습니다. 마감 시간({_deadline(m)})이 지나면 단추가 잠깁니다. "
            + (
                "HTML 문법도 확인했습니다."
                if "확인 완료" in m[-1].text
                else "HTML 문법 확인 명령은 돌리지 못했으니 브라우저에서 한 번 열어 보세요."
            )
        ),
    ],
    "guide": [
        lambda _: Turn(tools=[("read_file", {"path": NOTES})]),
        lambda _: Turn(
            tools=[
                (
                    "write_file",
                    {
                        "path": GUIDE,
                        "content": """# 오늘 점심, 같이 정해요

1. 함께 보낸 `index.html`을 엽니다.
2. 먹고 싶은 메뉴를 누릅니다. 마음이 바뀌면 다른 메뉴를 누르면 됩니다.
""",
                    },
                )
            ]
        ),
        lambda _: Turn(f"안내문을 `{GUIDE}`에 썼습니다. 여는 방법과 투표 방법을 담았습니다."),
        lambda m: Turn(
            "마감 시간이 빠졌네요. 넣겠습니다.",
            tools=[
                (
                    "edit_file",
                    {
                        "path": GUIDE,
                        "old": "다른 메뉴를 누르면 됩니다.\n",
                        "new": f"다른 메뉴를 누르면 됩니다.\n3. 투표는 **{_deadline(m)}에 마감**합니다.\n",
                    },
                )
            ],
        ),
        lambda m: Turn(f"안내문을 `{GUIDE}`에 썼습니다. 여는 방법, 투표 방법, 마감 시간({_deadline(m)})을 담았습니다."),
    ],
}
