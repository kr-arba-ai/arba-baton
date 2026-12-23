"""이 PC에서 도는 Strata 서버. 진짜 대신 같은 사건을 보내는 `fake_strata.py`를 켜서, 연결 상태와 대화를 확인한다."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import uvicorn
from langchain.agents import create_agent
from langchain.agents.structured_output import ProviderStrategy
from langchain_core.exceptions import ModelAPIError, ModelAuthenticationError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk, HumanMessage
from langchain_core.tools import tool
from pydantic import BaseModel, SecretStr

from baton.config import Settings
from baton.llm.errors import explain, outage, retryable
from baton.llm.registry import EFFORT, ModelRegistry
from baton.llm.strata import look
from tests.fake_strata import KEY, MODEL, FakeStrata, thoughts

SPEC = f"strata:{MODEL}"


class Trip(BaseModel):
    """여행"""

    city: str
    count: int


@tool
def add(a: int, b: int) -> int:
    """더한다."""
    return a + b


@dataclass
class Rig:
    server: FakeStrata
    url: str
    folder: Path

    async def models(self, key: str = KEY) -> ModelRegistry:
        """제공자를 다 둘러본 모델 목록. Strata 말고는 아무것도 없다."""
        gone, none = "http://127.0.0.1:9", "no-such-program"
        programs = {"claude_path": none, "codex_path": none, "antigravity_path": none}
        key_ = SecretStr(key)
        models = ModelRegistry(
            Settings(data_dir=self.folder, ollama_base_url=gone, strata_base_url=self.url, strata_api_key=key_, **programs)
        )
        await models.catalog()
        return models

    async def model(self, effort: str = "", key: str = KEY) -> BaseChatModel:
        return (await self.models(key)).get(SPEC, effort)


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    fake = FakeStrata()
    server = uvicorn.Server(uvicorn.Config(fake.app, port=0, log_config=None, timeout_graceful_shutdown=1))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    yield Rig(fake, f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/v1", tmp_path)
    server.should_exit = True
    await task


async def test_says_what_to_do_to_connect(rig: Rig) -> None:
    for key, told in {KEY: rig.url, "": "BATON_STRATA_API_KEY에 키를 적고", "wrong": "키가 맞지 않음", "한글": "키가 맞지 않음"}.items():
        found = await asyncio.to_thread(look, rig.url, key)
        assert found.ready is (key == KEY) and told in found.detail
        assert [m.name for m in found.models] == [MODEL] * found.ready, "별명과 그림 모델은 고를 수 없다"
    assert (await asyncio.to_thread(look, rig.url.removesuffix("v1"), KEY)).ready, "주소에서 /v1을 빼고 적어도 된다"
    rig.server.key = ""  # 키 없이 쓰게 해 둔 앱
    assert (await asyncio.to_thread(look, rig.url, "")).ready
    rig.server.loaded = False
    assert "올려 둔 모델이 없음" in (await asyncio.to_thread(look, rig.url, "")).detail
    assert "꺼져 있음" in look("http://127.0.0.1:9", KEY).detail


async def test_thinks_as_deep_as_the_model_can(rig: Rig) -> None:
    models = await rig.models()
    (found,) = next(p for p in await models.catalog() if p["id"] == "strata")["models"]
    assert found == {"id": SPEC, "name": MODEL, "efforts": ["none", "low", "high", "xhigh"], "effort": "", "light_effort": "low"}
    for wanted, sent in {"medium": "high", "max": "xhigh", "none": "none"}.items():
        assert (await _asked(rig, models.get(SPEC, wanted)))["reasoning"] == {"effort": sent}
        assert (models.get(SPEC, wanted).metadata or {})[EFFORT] == sent
    assert "reasoning" not in await _asked(rig, models.get(SPEC)), "고르지 않으면 Strata에서 정한 대로 생각한다"
    for wanted, sent in {"": "low", "none": "none", "medium": "high"}.items():  # 가벼운 일은 고르지 않았을 때만 얕게
        assert (await _asked(rig, models.get(SPEC, wanted, light=True)))["reasoning"] == {"effort": sent}
    for wanted in ("", "high"):  # 목록에 없는 모델은 정도를 받는지 모르므로 고른 것만 보낸다
        assert (models.get("strata:other", wanted, light=True).metadata or {})[EFFORT] == wanted


async def _asked(rig: Rig, model: BaseChatModel) -> dict[str, object]:
    rig.server.answers = [{"think": "인사하자", "text": "안녕"}]
    await model.ainvoke("안녕")
    return rig.server.asked[-1]


async def test_writes_as_it_goes(rig: Rig) -> None:
    rig.server.answers = [{"think": "인사하자", "text": "안녕하세요"}]
    chunks = [c async for c in (await rig.model()).astream("안녕")]
    assert [c.text for c in chunks if c.text] == list("안녕하세요")
    whole = sum(chunks[1:], chunks[0])
    assert isinstance(whole, AIMessageChunk) and whole.usage_metadata
    assert whole.usage_metadata["input_tokens"] == 100 and whole.usage_metadata["output_token_details"] == {"reasoning": 15}
    assert not rig.server.asked[0]["store"]


async def test_remembers_its_thoughts_while_using_tools(rig: Rig) -> None:
    rig.server.answers = [
        {"think": "먼저 더해 보자", "call": ("add", {"a": 1, "b": 2})},
        {"think": "결과가 나왔다", "text": '{"city": "서울", "count": 3}'},
    ]
    agent = create_agent(await rig.model(), [add], response_format=ProviderStrategy(Trip))
    state = await agent.ainvoke({"messages": [HumanMessage("더해서 알려 줘")]})
    assert state["structured_response"] == Trip(city="서울", count=3)
    assert thoughts(rig.server.asked[1]) == ["먼저 더해 보자"]


async def test_failures_say_whether_to_try_again(rig: Rig) -> None:
    rig.server.answers = [{"think": "글쎄", "error": {"code": "structured_output_failed", "message": "model did not return valid JSON"}}]
    with pytest.raises(ModelAPIError) as failed:
        await (await rig.model()).ainvoke("안녕")
    assert retryable(failed.value) and explain(failed.value).startswith("모델이 답을 끝까지 만들지 못했습니다")

    model, rig.server.loaded = await rig.model(), False
    with pytest.raises(ModelAPIError) as unloaded:
        await model.ainvoke("안녕")
    assert outage(unloaded.value) and "Load a native Strata model" in explain(unloaded.value), "왜 안 되는지 Strata가 한 말을 보여 준다"

    rig.server.key, rig.server.loaded = "changed", True
    with pytest.raises(ModelAuthenticationError) as refused:
        await (await rig.model()).ainvoke("안녕")
    assert outage(refused.value) and not retryable(refused.value)


async def test_local_work_stays_on_this_pc(rig: Rig) -> None:
    models = await rig.models()
    assert models.light(SPEC, "claude-code:claude-haiku-5-5") == SPEC
    assert models.backups(SPEC, ["codex:gpt-6-luna", "ollama:qwen3", SPEC]) == ("ollama:qwen3",)
    assert models.backups("codex:gpt-6-luna", ["claude-code:claude-haiku-5-5", SPEC]) == ("claude-code:claude-haiku-5-5", SPEC)


async def test_knows_how_much_it_can_read(rig: Rig) -> None:
    assert ((await rig.model()).profile or {})["max_input_tokens"] == 131072
