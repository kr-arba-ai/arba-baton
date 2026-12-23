"""Strata: 이 PC의 그래픽 카드로 모델을 돌리는 로컬 서버.

OpenAI의 Responses API를 그대로 흉내 내므로 LangChain의 `ChatOpenAI`로 부르고, 다른 점만 여기서 맞춘다. Chat Completions도
있지만 그쪽은 LangChain이 모델의 생각을 버린다. Responses로 부르면 도구를 쓰는 동안 앞의 생각을 이어 간다.

주소는 앱에 'API 기본 URL'로 나오는 것(포트 47831)을 쓴다. 앱이 띄운 엔진도 다른 포트에서 같은 API로 답하지만, 그쪽 키는
모델을 올릴 때마다 바뀐다. 앱에서 만든 키는 `.env`의 `BATON_STRATA_API_KEY`에 적는다. 요청은 하나씩 차례로 처리된다.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
from langchain_core.exceptions import ModelAPIError, ModelError
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.model_profile import ModelProfile
from langchain_core.outputs import ChatGenerationChunk
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from baton.domain.effort import Efforts
from baton.llm.look import Look, ModelInfo

KEY = "BATON_STRATA_API_KEY"
QUIET = 600.0  # 답이 없어도 기다리는 시간(초). 내려가 있던 모델을 다시 올리는 동안에는 아무 소식이 없다

# 이름이 이렇게 시작하는 모델에서 실제로 서로 다른 단계. 서버가 알려 주지 않아서 적어 둔다. 기본 단계는 Strata의 설정에서
# 바꿀 수 있어 적지 않는다: 고르지 않으면 보내지 않고, 서버가 정한 대로 생각하게 한다.
LEVELS = {
    "qwen4": ("none", "low", "high", "xhigh"),
    "qwen3.": ("none", "low", "medium", "high"),
    "ornith-": ("none", "low", "medium", "high"),
    "hy4-flash": ("none", "high", "max"),
    "nemochonk": ("none", "low", "high", "max"),
    "inkling-2": ("none", "minimal", "low", "medium", "high", "xhigh", "max"),
}


class ChatStrata(ChatOpenAI):
    def _get_request_payload(self, input_: LanguageModelInput, *, stop: list[str] | None = None, **kwargs: Any) -> dict[str, Any]:
        """LangChain은 생각을 시작할 때 온 빈 `content`를 그대로 되돌려 보낸다. 서버가 그것부터 읽어 앞의 생각을 잊으므로 뺀다."""
        payload: dict[str, Any] = super()._get_request_payload(input_, stop=stop, **kwargs)
        payload["input"] = [
            {k: v for k, v in item.items() if k != "content"} if item.get("type") == "reasoning" else item for item in payload["input"]
        ]
        return payload

    async def _astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ChatGenerationChunk]:
        """서버가 형식에 맞는 답을 만들지 못했을 때 등은 LangChain이 그냥 `ValueError`로 알린다. 다시 해 볼 수 있는 모델 오류로 바꾼다."""
        try:
            async for chunk in super()._astream(*args, **kwargs):
                yield chunk
        except ValueError as error:
            if isinstance(error, ModelError):
                raise
            raise ModelAPIError(str(error)) from error


def chat(url: str, key: str, model: str, effort: str | None, *, window: int) -> ChatStrata:
    return ChatStrata(
        model=model,
        base_url=_api(url),
        api_key=SecretStr(key or "none"),  # 비워 두면 OPENAI_API_KEY를 대신 보낸다
        default_headers={"User-Agent": "Baton"},  # Strata의 요청 목록에 보이는 이름
        reasoning_effort=effort,
        use_responses_api=True,
        store=False,
        include=["reasoning.encrypted_content"],
        streaming=True,  # 한꺼번에 받으면 답이 다 될 때까지 소식이 없어 긴 답을 기다리다 끊긴다
        stream_chunk_timeout=QUIET,
        require_finish_signal=True,
        max_retries=0,
        profile=ModelProfile(max_input_tokens=window) if window else None,
    )


def look(url: str, key: str) -> Look:
    """서버가 켜져 있는지, 키가 맞는지, 어떤 모델을 올렸는지 본다."""
    url, wrong = _api(url), Look(False, f"키가 맞지 않음. {KEY}를 확인해야 함")
    if not key.isascii():  # 요청에 실어 보낼 수도 없는 글자다
        return wrong
    try:
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        answer = httpx.get(f"{url}/models", headers=headers, timeout=httpx.Timeout(5, connect=0.7))
        if answer.status_code == 401:
            return wrong if key else Look(False, f"{KEY}에 키를 적고 바톤을 다시 켜야 함")
        models = tuple(
            ModelInfo(model["id"], _efforts(model["id"]), model.get("context_length", 0))
            for model in answer.raise_for_status().json()["data"]
            if "alias_of" not in model and "text" in model["architecture"]["output_modalities"]  # 별명과 그림 모델은 뺀다
        )
    except (httpx.HTTPStatusError, ValueError, KeyError, TypeError):
        return Look(False, f"Strata가 아닌 서버가 답함 ({url})")
    except (httpx.HTTPError, httpx.InvalidURL):
        return Look(False, f"꺼져 있음 ({url})")
    return Look(True, url, models) if models else Look(False, "켜져 있지만 올려 둔 모델이 없음")


def _api(url: str) -> str:
    """앱이 보여 주는 주소는 `/v1`로 끝난다. 빼고 적어도 되게 한다."""
    return f"{url.rstrip('/').removesuffix('/v1')}/v1"


def _efforts(name: str) -> Efforts:
    return Efforts(next((levels for start, levels in LEVELS.items() if name.startswith(start)), ()))
