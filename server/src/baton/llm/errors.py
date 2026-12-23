"""모델 호출이 실패했을 때 무엇을 할지 가르는 기준."""

from __future__ import annotations

import httpx
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.exceptions import (
    ContextOverflowError,
    IncompleteStreamError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelTimeoutError,
)

# LangChain이 표준 오류로 바꿔 주지 않는 연결 오류(Ollama)와, 답이 오다가 끊긴 오류(OpenAI)
_NETWORK = (ConnectionError, TimeoutError, httpx.TransportError)
# 모델 쪽의 실패. 대체 모델로 넘어갈 이유가 된다. 우리 코드의 오류는 다른 모델로도 똑같이 난다
MODEL_FAILED: tuple[type[Exception], ...] = (ModelError, *_NETWORK)
# 요청의 내용 때문에 난 오류. 다른 요청은 잘될 수 있다
_REQUEST = (ContextOverflowError, ModelRefusalError, ModelInvalidRequestError)

_ADVICE: dict[type[Exception] | tuple[type[Exception], ...], str] = {
    ModelAuthenticationError: "모델에 로그인할 수 없습니다. 설정에서 연결 상태를 확인한 뒤 이어서 하세요.",
    ModelPermissionDeniedError: "이 모델을 쓸 권한이 없습니다. 다른 모델을 고르세요.",
    ModelNotFoundError: "그런 이름의 모델이 없습니다. 설정에서 모델을 확인하세요.",
    ModelRateLimitError: "모델 사용 한도에 닿았습니다. 한도가 풀린 뒤 이어서 하면 멈춘 곳부터 계속합니다.",
    (ModelTimeoutError, TimeoutError): "모델이 제시간에 답하지 않았습니다. 이어서 하면 멈춘 곳부터 계속합니다.",
    (ModelConnectionError, *_NETWORK): "모델에 연결하지 못했습니다. 인터넷 연결이나 로컬 모델 서버를 확인한 뒤 이어서 하세요.",
    (ModelAPIError, IncompleteStreamError): "모델이 답을 끝까지 만들지 못했습니다. 이어서 하면 멈춘 곳부터 계속합니다.",
    ModelRefusalError: "모델이 이 요청에 답하기를 거절했습니다.",
    ModelCallLimitExceededError: "모델이 같은 일을 되풀이해 멈췄습니다. 생각하는 정도를 높이거나 다른 모델로 해 보세요.",
}


def retryable(error: Exception) -> bool:
    """잠깐 기다렸다 다시 하면 될 만한가."""
    return error.is_retryable if isinstance(error, ModelError) else isinstance(error, _NETWORK)


def outage(error: Exception) -> bool:
    """모델을 쓸 수 없는 상태인가(로그인, 한도, 연결). 이러면 다른 단계를 해 봐야 똑같이 실패한다."""
    return isinstance(error, _NETWORK) or (isinstance(error, ModelError) and not isinstance(error, _REQUEST))


def explain(error: Exception) -> str:
    """사용자에게 보여 줄 말. 무엇을 하면 되는지까지 적는다."""
    detail = str(error).strip()
    if isinstance(reason := getattr(error, "body", None), str) and reason not in detail:
        detail = f"{detail}: {reason}"  # `{"error": "까닭"}`으로 답하는 서버. OpenAI SDK는 그 까닭을 여기에만 넣어 둔다
    for kind, advice in _ADVICE.items():
        if isinstance(error, kind):
            return f"{advice}\n{detail}" if detail else advice
    return detail or type(error).__name__
