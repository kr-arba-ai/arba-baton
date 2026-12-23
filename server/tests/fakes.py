"""시험용 가짜들: 각본대로 답하는 모델, DB 없이 답을 기다리는 승인."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ConfigDict, Field

from baton.context import Meter, RunContext, Services
from baton.domain.policy import RunOptions
from baton.domain.roles import BUILTIN
from baton.guard.vault import Vault
from baton.llm.registry import SPEC
from baton.runtime.approvals import Decision
from baton.runtime.gate import Gate
from baton.workspace import Workspace


class Call:
    """모델이 받은 호출 하나. 각본은 이것을 보고 무엇을 답할지 정한다."""

    def __init__(self, messages: list[BaseMessage], schema: str, tools: list[str]):
        self.messages, self.schema, self.tools = messages, schema, tools

    @property
    def text(self) -> str:
        return "\n".join(m.text for m in self.messages)

    @property
    def last(self) -> BaseMessage:
        return self.messages[-1]


Script = Callable[[Call], Any]


class FakeModel(BaseChatModel):
    """`script(call)`이 돌려준 것을 답으로 낸다: 글, dict(구조화 출력), AIMessage, 예외. 비동기 함수여도 된다."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    script: Script
    calls: list[Call] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable[Any, AIMessage]:
        return self.bind(tools=[t if isinstance(t, dict) else convert_to_openai_tool(t) for t in tools], **kwargs)

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: CallbackManagerForLLMRun | None = None, **kwargs: Any
    ) -> ChatResult:
        raise NotImplementedError

    async def _answer(self, messages: list[BaseMessage], kwargs: dict[str, Any]) -> AIMessage:
        schema = (kwargs.get("response_format") or {}).get("json_schema", {}).get("name", "")
        call = Call(messages, schema, [t.get("function", t).get("name", "") for t in kwargs.get("tools", [])])
        self.calls.append(call)
        answer = self.script(call)
        if hasattr(answer, "__await__"):
            answer = await answer
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, dict):
            answer = json.dumps(answer, ensure_ascii=False)
        return answer if isinstance(answer, AIMessage) else AIMessage(str(answer), usage_metadata=usage(100, 10))

    async def _agenerate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: AsyncCallbackManagerForLLMRun | None = None, **kwargs: Any
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=await self._answer(messages, kwargs))])

    async def _astream(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: AsyncCallbackManagerForLLMRun | None = None, **kwargs: Any
    ) -> AsyncIterator[ChatGenerationChunk]:
        answer = await self._answer(messages, kwargs)
        if answer.additional_kwargs.get("retries"):  # 구독 CLI가 모델 서버를 다시 부르는 동안
            yield ChatGenerationChunk(message=AIMessageChunk(content="", additional_kwargs={"retries": 1}))
            await asyncio.sleep(0.3)
        text = answer.text
        for i in range(0, len(text), 20):
            yield ChatGenerationChunk(message=AIMessageChunk(content=text[i : i + 20]))
        calls = [
            {"name": c["name"], "args": json.dumps(c["args"], ensure_ascii=False), "id": c["id"], "index": i, "type": "tool_call_chunk"}
            for i, c in enumerate(answer.tool_calls)
        ]
        yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=calls, usage_metadata=answer.usage_metadata))


def usage(given: int, made: int) -> Any:
    return {"input_tokens": given, "output_tokens": made, "total_tokens": given + made}


def use(name: str, text: str = "", **args: Any) -> AIMessage:
    """도구를 부르는 답."""
    call = {"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:8]}", "type": "tool_call"}
    return AIMessage(text, tool_calls=[call], usage_metadata=usage(100, 10))


def step(step_id: str, role: str = "writer", after: Sequence[str] = (), outputs: Sequence[str] = (), done_when: str = "") -> dict[str, Any]:
    return {
        "id": step_id,
        "title": f"{step_id} 하기",
        "role": role,
        "instruction": f"{step_id}를 하라",
        "after": list(after),
        "outputs": list(outputs),
        "done_when": done_when,
    }


def lead(*steps: dict[str, Any], answer: str = "") -> dict[str, Any]:
    return {"title": "제목", "answer": answer, "summary": "요약", "steps": list(steps)}


class FakeModels:
    def __init__(self, script: Script, backup: Script | None = None):
        self.model = FakeModel(script=script, metadata={SPEC: "demo:fake"})
        self.backup = FakeModel(script=backup or script, metadata={SPEC: "demo:backup"})
        self.asked: list[tuple[str, str, bool]] = []  # 고른 모델, 생각하는 정도, 가벼운 일인지

    async def catalog(self) -> list[dict[str, Any]]:
        return []

    def get(self, spec: str, effort: str = "", *, light: bool = False) -> FakeModel:
        self.asked.append((spec, effort, light))
        return self.backup if spec == "demo:backup" else self.model

    def light(self, spec: str, chosen: str) -> str:
        return chosen

    def backups(self, spec: str, chosen: Sequence[str]) -> tuple[str, ...]:
        return tuple(chosen)

    def web_tools(self, spec: str) -> list[dict[str, Any]]:
        return []

    def embeddings(self) -> None:
        return None

    async def close(self) -> None:
        pass


class FakeApprovals:
    """미리 정한 답을 준다. 정하지 않은 요청은 허락한다."""

    def __init__(self, answers: dict[str, Decision] | None = None):
        self.answers, self.asked = answers or {}, []

    async def ask(self, context: RunContext, *, key: str, kind: str, title: str, detail: dict[str, Any]) -> Decision:
        self.asked.append((kind, key, detail))
        return self.answers.pop(kind, None) or Decision(action="approve")


class FakeKnowledge:
    async def titles(self, limit: int) -> list[str]:
        return []


class FakeWiki:
    async def index(self, limit: int, near: str = "") -> list[dict[str, Any]]:
        return []


def make_context(
    script: Script,
    folder: Path,
    *,
    approvals: Any = None,
    backup: Script | None = None,
    levels: Mapping[str, Any] | None = None,  # 설정에서 정한 생각하는 정도들
    **options: Any,
) -> RunContext:
    return RunContext(
        run_id=f"run_{uuid.uuid4().hex[:8]}",
        options=RunOptions(**{"approval": "none", **options}),
        agents={a.id: a for a in BUILTIN},
        workspace=Workspace(folder).create(),
        vault=Vault(enabled=options.get("privacy", True)),
        meter=Meter(options.get("budget_usd")),
        gate=Gate(),
        services=Services(
            models=FakeModels(script, backup), approvals=approvals or FakeApprovals(), knowledge=FakeKnowledge(), wiki=FakeWiki(), mcp=None
        ),  # type: ignore[arg-type]
        model="demo:fake",
        light_model="demo:fake",
        fallback_models=("demo:backup",) if backup else (),
        **(levels or {}),
    )
