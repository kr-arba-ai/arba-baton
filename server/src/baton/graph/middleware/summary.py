"""긴 대화 줄이기: 문맥 창이 차기 전에 앞부분을 가벼운 모델로 요약해 바꾼다."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from langchain.agents.middleware import AgentState, SummarizationMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, BaseMessage, get_buffer_string
from langgraph.constants import TAG_NOSTREAM

from baton.context import RunContext

KEEP = 12  # 그대로 남길 최근 메시지 수

PROMPT = """아래는 일하던 에이전트의 대화 앞부분이다. 이 부분을 지우고 너의 요약으로 바꾼다. 이어서 일하는 데 필요한 것만 남겨라.

- 맡은 일과 지켜야 할 조건
- 지금까지 한 일, 만들거나 고친 파일의 경로
- 알아낸 사실과 출처 주소
- 실패한 시도와 그 이유
- 남은 일

{messages}"""


def summarization(context: RunContext, model: BaseChatModel) -> SummarizationMiddleware[AgentState[Any], RunContext]:
    light = context.services.models.get(context.light_model, context.light_effort, light=True)

    async def summarize(messages: list[AnyMessage]) -> str:
        text = context.vault.mask(get_buffer_string(messages, format="xml"))
        await context.vault.save()
        return (await light.ainvoke(PROMPT.replace("{messages}", text), {"tags": [TAG_NOSTREAM]})).text

    window = (model.profile or {}).get("max_input_tokens") or 100_000
    return SummarizationMiddleware(
        light,
        trigger=("tokens", min(int(window * 0.6), 150_000)),
        keep=("messages", KEEP),
        token_counter=estimate_tokens,
        trim_tokens_to_summarize=None,
        summarizer=summarize,
    )


def estimate_tokens(messages: Iterable[Any]) -> int:
    """마지막 답에 적힌 실제 사용량에, 그 뒤에 붙은 글을 어림해 더한다.

    흔히 쓰는 '네 글자에 한 토큰' 어림은 한국어를 서너 배 적게 센다. 그래서 영문자가 아닌 글자는 거의 한 토큰으로 본다.
    """
    total = 0.0
    for message in reversed(list(messages)):
        if isinstance(message, AIMessage) and message.usage_metadata:
            return int(total) + message.usage_metadata["total_tokens"]
        text = message.text if isinstance(message, BaseMessage) else str(message)
        narrow = sum(1 for c in text if c.isascii())
        total += narrow / 3.5 + (len(text) - narrow) * 0.9
    return int(total)
