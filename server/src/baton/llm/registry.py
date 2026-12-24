"""모델 찾기. `제공자:모델`로 적은 이름을 LangChain 채팅 모델로 바꾼다.

예: `claude-code:claude-opus-5-6`, `codex:gpt-6-luna`, `anthropic:claude-opus-5-5`, `strata:qwen4-35b`.
어떤 제공자든 같은 `BaseChatModel`이라 그래프와 미들웨어는 제공자를 모른다. 생각하는 정도도 여기서 모델에 맞춘다.
"""

from __future__ import annotations

import asyncio
import logging
import os
import runpy
import time
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import httpx
from langchain.chat_models import init_chat_model
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from baton.config import Settings
from baton.domain.effort import Efforts
from baton.llm import strata
from baton.llm.bge import BgeM3
from baton.llm.cli.antigravity import AntigravityDriver, ChatAntigravity
from baton.llm.cli.chat import ChatCli
from baton.llm.cli.claude import ChatClaudeCode, ClaudeDriver
from baton.llm.cli.codex import ChatCodex, CodexDriver
from baton.llm.cli.errors import CliMissing
from baton.llm.cli.pool import CliRuntime
from baton.llm.demo import DemoChatModel
from baton.llm.look import Look, ModelInfo

log = logging.getLogger(__name__)

SPEC = "baton_model"  # 모델의 metadata에서 `제공자:모델`이 들어 있는 칸
EFFORT = "baton_effort"  # 그 모델에 보낸 생각하는 정도가 들어 있는 칸
LIGHT = "low"  # 확인과 요약처럼 가벼운 일을 할 때, 따로 정하지 않았으면 이만큼만 생각한다
CATALOG_FOR = 60.0  # 제공자의 상태를 다시 확인하는 간격(초)


class UnknownModel(ValueError):
    """모델 이름을 읽을 수 없거나 제공자가 준비되지 않았다."""


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    needs: str  # 쓰려면 필요한 것
    env: str = ""  # 필요한 환경변수
    package: str = ""  # 모델 목록(profile)이 들어 있는 LangChain 패키지
    prefix: str = ""  # 목록에서 보여 줄 모델 이름의 앞부분
    light: str = ""  # 확인과 요약처럼 가벼운 일을 맡길 모델
    web_tools: tuple[dict[str, Any], ...] = ()  # 제공자가 스스로 실행하는 웹 도구
    local: bool = False  # 이 PC에서 돌아서 보낸 내용이 밖으로 나가지 않는다


PROVIDERS = {
    p.id: p
    for p in (
        Provider(
            "claude-code",
            "Claude Code (구독)",
            "Claude Code 설치와 로그인",
            package="langchain_anthropic",
            prefix="claude-",
            light="claude-haiku-5-5",
            web_tools=({"type": "web_search"}, {"type": "web_fetch"}),
        ),
        Provider("codex", "Codex (ChatGPT 구독)", "Codex CLI 설치와 로그인", light="gpt-6-luna", web_tools=({"type": "web_search"},)),
        Provider(
            "antigravity",
            "Antigravity (구독)",
            "Antigravity CLI 설치와 로그인",
            light="gemini-helium",
            web_tools=({"type": "web_search"},),
        ),
        Provider(
            "anthropic",
            "Anthropic API",
            "ANTHROPIC_API_KEY",
            env="ANTHROPIC_API_KEY",
            package="langchain_anthropic",
            prefix="claude-",
            light="claude-haiku-5-5",
            web_tools=(
                {"type": "web_search_20260318", "name": "web_search", "max_uses": 8},
                {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8},
            ),
        ),
        Provider(
            "openai",
            "OpenAI API",
            "OPENAI_API_KEY",
            env="OPENAI_API_KEY",
            package="langchain_openai",
            prefix="gpt-",
            light="gpt-6-luna",
            web_tools=({"type": "web_search"},),
        ),
        Provider(
            "google_genai",
            "Google Gemini API",
            "GOOGLE_API_KEY",
            env="GOOGLE_API_KEY",
            package="langchain_google_genai",
            prefix="gemini-",
        ),
        Provider("strata", "Strata (로컬)", "Strata 실행", local=True),
        Provider("ollama", "Ollama (로컬)", "Ollama 실행", local=True),
        Provider("compatible", "OpenAI 호환 서버", "BATON_COMPATIBLE_BASE_URL"),
        Provider("demo", "데모 (키 없이 체험)", "", local=True),
    )
}


def split_spec(spec: str) -> tuple[str, str]:
    provider, _, model = spec.partition(":")
    if provider not in PROVIDERS or not model:
        raise UnknownModel(f"모델은 `제공자:모델`로 적어야 합니다. 받은 값: {spec!r}")
    return provider, model


class ModelRegistry:
    def __init__(self, settings: Settings):
        self.settings = settings
        data, most = settings.data_dir, settings.cli_max_sessions
        self._clis: dict[str, tuple[type[ChatCli], CliRuntime]] = {
            "claude-code": (ChatClaudeCode, CliRuntime(ClaudeDriver(settings.claude_path, data / "claude", most))),
            "codex": (ChatCodex, CliRuntime(CodexDriver(settings.codex_path, data / "codex", most))),
            # 약관이 한 사람이 쓰는 정도를 넘는 자동 호출을 막으므로 나란히 여는 수를 낮게 둔다
            "antigravity": (
                ChatAntigravity,
                CliRuntime(AntigravityDriver(settings.antigravity_path, data / "antigravity", min(most, 3))),
            ),
        }
        self._cache: dict[tuple[str, str, ModelInfo | None], BaseChatModel] = {}
        self._catalog: list[dict[str, Any]] = []
        self._known: dict[str, ModelInfo] = {}  # 목록에 있는 모델. 이름을 직접 적은 모델은 여기에 없다
        self._looked_at = float("-inf")
        self._looking = asyncio.Lock()
        self._refreshing: asyncio.Task[None] | None = None

    async def close(self) -> None:
        await asyncio.gather(*(runtime.close() for _, runtime in self._clis.values()))

    def get(self, spec: str, effort: str = "", *, light: bool = False) -> BaseChatModel:
        """`effort`가 그 모델에 없는 단계면 가장 가까운 단계로 부른다. 비어 있으면 모델의 기본으로, 가벼운 일(`light`)이면 얕게 부른다."""
        known = self._known.get(spec)
        if known:  # 목록에 없는 모델은 어떤 단계를 받는지 모르므로 사람이 고른 것만 그대로 보낸다
            effort = known.efforts.fit(effort or (LIGHT if light else ""))
        key = (spec, effort, known)
        if key not in self._cache:
            model = self._build(*split_spec(spec), effort or None, known)
            model.metadata = {SPEC: spec, EFFORT: effort}  # 콜백(추적)과 미들웨어가 지금 무슨 모델인지 알 수 있게 달아 둔다
            self._cache[key] = model
        return self._cache[key]

    def _build(self, provider: str, model: str, effort: str | None, known: ModelInfo | None) -> BaseChatModel:
        s = self.settings
        # 재시도는 ModelRetryMiddleware 한 곳에서만 한다. SDK까지 다시 하면 횟수가 곱으로 늘어난다.
        match provider:
            case "claude-code" | "codex" | "antigravity":
                chat, runtime = self._clis[provider]
                return chat(model=model, reasoning_effort=effort, runtime=runtime)
            case "openai":
                return init_chat_model(model, model_provider=provider, reasoning_effort=effort, use_responses_api=True, max_retries=0)
            case "anthropic" | "google_genai":
                return init_chat_model(model, model_provider=provider, reasoning_effort=effort, max_retries=0)
            case "strata":
                key = s.strata_api_key.get_secret_value()
                return strata.chat(s.strata_base_url, key, model, effort, window=known.window if known else 0)
            case "ollama":
                return init_chat_model(model, model_provider=provider, base_url=s.ollama_base_url)
            case "compatible":
                if not s.compatible_base_url:
                    raise UnknownModel("BATON_COMPATIBLE_BASE_URL을 정해야 합니다")
                key = s.compatible_api_key.get_secret_value() or "none"
                return init_chat_model(
                    model, model_provider="openai", reasoning_effort=effort, base_url=s.compatible_base_url, api_key=key, max_retries=0
                )
            case _:
                return DemoChatModel(model=model, delay=s.demo_delay)

    def light(self, spec: str, chosen: str) -> str:
        """`spec`으로 도는 작업에서 확인과 요약처럼 가벼운 일을 맡길 모델.

        설정에서 고른 모델(`chosen`)이 다른 제공자의 것이면 쓰지 않는다. 로컬 모델로 돌리는 작업의 내용이 밖으로 나가면 안 된다.
        그때는 같은 제공자의 가벼운 모델을 쓰고, 그것도 없으면 하던 모델이 맡는다.
        """
        provider = split_spec(spec)[0]
        if split_spec(chosen)[0] == provider:
            return chosen
        light = f"{provider}:{PROVIDERS[provider].light}"
        return light if light in self._known else spec

    def backups(self, spec: str, chosen: Iterable[str]) -> tuple[str, ...]:
        """`spec`이 답하지 못할 때 차례로 쓸 모델. 같은 까닭으로, 로컬 모델로 돌리는 작업은 다른 로컬 모델로만 넘어간다."""
        inside = PROVIDERS[split_spec(spec)[0]].local
        return tuple(m for m in chosen if m != spec and (not inside or PROVIDERS[split_spec(m)[0]].local))

    def web_tools(self, spec: str) -> list[dict[str, Any]]:
        return [dict(t) for t in PROVIDERS[split_spec(spec)[0]].web_tools]

    def embeddings(self) -> Embeddings | None:
        """의미 검색에 쓸 임베딩 모델. 정하지 않았으면 None."""
        if not self.settings.embedding_model:
            return None
        from langchain.embeddings import init_embeddings

        provider, _, model = self.settings.embedding_model.partition(":")
        if provider == "local":
            if model != "bge-m3":
                raise ValueError(f"바톤 안에서 돌릴 수 있는 임베딩 모델은 local:bge-m3뿐입니다: {self.settings.embedding_model}")
            return BgeM3(self.settings.data_dir / "models" / model)
        extra = {"base_url": self.settings.ollama_base_url} if provider == "ollama" else {}
        return init_embeddings(model, provider=provider, **extra)

    # 화면에 보여 줄 상태 ---------------------------------------

    async def catalog(self, *, fresh: bool = False) -> list[dict[str, Any]]:
        """제공자별 준비 상태와 고를 수 있는 모델.

        확인에 몇 초 걸리는 CLI가 있다. 확인한 지 오래됐으면 전에 본 것을 먼저 주고 뒤에서 다시 확인한다.
        """
        if fresh or not self._catalog:
            await self._refresh(fresh)
        elif time.monotonic() - self._looked_at > CATALOG_FOR and (self._refreshing is None or self._refreshing.done()):
            self._refreshing = asyncio.create_task(self._refresh(True), name="baton-catalog")
        return self._catalog

    async def _refresh(self, again: bool) -> None:
        async with self._looking:
            if again or not self._catalog:
                looks = await asyncio.to_thread(self._look_all)
                self._known |= {f"{p.id}:{m.name}": m for p, look in looks for m in look.models}  # 잠깐 답이 없어도 전에 본 모델은 남긴다
                self._catalog = [
                    {
                        "id": p.id,
                        "name": p.name,
                        "needs": p.needs,
                        "ready": look.ready,
                        "detail": look.detail,
                        "models": [
                            {
                                "id": f"{p.id}:{m.name}",
                                "name": m.name,
                                "efforts": list(m.efforts.levels),
                                "effort": m.efforts.default,
                                "light_effort": m.efforts.fit(LIGHT),
                            }
                            for m in look.models
                        ],
                        "web": bool(p.web_tools),
                    }
                    for p, look in looks
                ]
                self._looked_at = time.monotonic()

    def _look_all(self) -> list[tuple[Provider, Look]]:
        def look(provider: Provider) -> tuple[Provider, Look]:
            try:
                return provider, self._look(provider)
            except Exception:  # CLI가 새 판에서 다른 모양으로 답하는 등. 그것 때문에 다른 모델까지 못 쓰게 되면 안 된다
                log.exception("%s의 상태를 확인하지 못함", provider.name)
                return provider, Look(False, "상태를 확인하지 못함")

        with ThreadPoolExecutor(len(PROVIDERS)) as pool:
            return list(pool.map(look, PROVIDERS.values()))

    def _look(self, provider: Provider) -> Look:
        match provider.id:
            case "claude-code" | "codex" | "antigravity":
                try:
                    look = self._clis[provider.id][1].driver.look()
                except CliMissing:
                    look = Look(False, "설치되어 있지 않음")
                return look if look.models else replace(look, models=_profiled(provider))
            case "strata":
                return strata.look(self.settings.strata_base_url, self.settings.strata_api_key.get_secret_value())
            case "ollama":
                url, models = self.settings.ollama_base_url, self._ollama_models()
                return Look(True, url, models) if models else Look(False, f"꺼져 있거나 받아 둔 모델이 없음 ({url})")
            case "compatible":
                return Look(bool(self.settings.compatible_base_url), self.settings.compatible_base_url)
            case "demo":
                return Look(True, "정해진 답을 내는 가짜 모델", (ModelInfo("team", Efforts(("low", "medium", "high"), "medium")),))
            case _:
                return Look(bool(os.environ.get(provider.env)), "", _profiled(provider))

    def _ollama_models(self) -> tuple[ModelInfo, ...]:
        try:
            body = httpx.get(f"{self.settings.ollama_base_url}/api/tags", timeout=0.7).json()
            return tuple(ModelInfo(m["name"]) for m in body.get("models", []))
        except (httpx.HTTPError, ValueError, KeyError):
            return ()


def _profiled(provider: Provider) -> tuple[ModelInfo, ...]:
    """LangChain 패키지에 들어 있는 모델 목록에서 도구를 쓸 수 있는 최신 모델을 고른다."""
    found = find_spec(provider.package) if provider.package else None
    if found is None or found.origin is None:
        return ()
    try:
        # 패키지째 불러오면 몇 초가 걸리고, 그 사이 다른 스레드도 불러오면 서로 막힐 수 있다. 목록이 든 파일만 읽는다.
        profiles = runpy.run_path(str(Path(found.origin).parent / "data" / "_profiles.py"))["_PROFILES"]
    except (OSError, KeyError):
        return ()
    usable = [
        (profile.get("release_date") or "", name)
        for name, profile in profiles.items()
        if name.startswith(provider.prefix)
        and profile.get("tool_calling")
        and profile.get("text_outputs")
        and not name[-8:].isdigit()
        and not any(word in name for word in ("preview", "image", "audio", "mythos", "healthcare", "latest"))
    ]
    return tuple(ModelInfo(name, _efforts(profiles[name])) for _, name in sorted(usable, reverse=True)[:12])


def _efforts(profile: Mapping[str, Any]) -> Efforts:
    return Efforts.of(profile.get("reasoning_effort_levels") or (), profile.get("reasoning_effort_default"))
