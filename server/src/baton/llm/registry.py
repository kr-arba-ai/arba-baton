"""모델 찾기. `제공자:모델`로 적은 이름을 LangChain 채팅 모델로 바꾼다.

예: `claude-code:claude-opus-5-6`, `anthropic:claude-opus-5-5`, `openai:gpt-6-luna`, `ollama:qwen3`.
어떤 제공자든 같은 `BaseChatModel`이라 그래프와 미들웨어는 제공자를 모른다.
"""

from __future__ import annotations

import asyncio
import json
import os
import runpy
import shutil
import subprocess
import time
from dataclasses import dataclass
from functools import cached_property
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import httpx
from langchain.chat_models import init_chat_model
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from baton import procs
from baton.config import Settings
from baton.llm.claude_code import ChatClaudeCode
from baton.llm.claude_code.pool import ClaudeCodeRuntime
from baton.llm.demo import DemoChatModel

SPEC = "baton_model"  # 모델의 metadata에서 `제공자:모델`이 들어 있는 칸
CATALOG_FOR = 60.0  # 제공자의 상태를 다시 확인하는 간격(초). Claude Code 로그인 확인이 1초쯤 걸린다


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
    web_tools: tuple[dict[str, Any], ...] = ()  # 제공자가 스스로 실행하는 웹 도구


PROVIDERS = {
    p.id: p
    for p in (
        Provider(
            "claude-code",
            "Claude Code (구독)",
            "Claude Code 설치와 로그인",
            package="langchain_anthropic",
            prefix="claude-",
            web_tools=({"type": "web_search"}, {"type": "web_fetch"}),
        ),
        Provider(
            "anthropic",
            "Anthropic API",
            "ANTHROPIC_API_KEY",
            env="ANTHROPIC_API_KEY",
            package="langchain_anthropic",
            prefix="claude-",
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
        Provider("ollama", "Ollama (로컬)", "Ollama 실행"),
        Provider("compatible", "OpenAI 호환 서버", "BATON_COMPATIBLE_BASE_URL"),
        Provider("demo", "데모 (키 없이 체험)", ""),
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
        self._cache: dict[tuple[str, str], BaseChatModel] = {}
        self._catalog: list[dict[str, Any]] = []
        self._looked_at = float("-inf")
        self._looking = asyncio.Lock()

    @cached_property
    def claude(self) -> ClaudeCodeRuntime:
        return ClaudeCodeRuntime(self.settings.claude_max_processes)

    async def close(self) -> None:
        if "claude" in self.__dict__:
            await self.claude.close()

    def get(self, spec: str, effort: str = "") -> BaseChatModel:
        key = (spec, effort)
        if key not in self._cache:
            model = self._build(*split_spec(spec), effort or None)
            model.metadata = {SPEC: spec}  # 콜백(추적)과 미들웨어가 지금 무슨 모델인지 알 수 있게 달아 둔다
            self._cache[key] = model
        return self._cache[key]

    def _build(self, provider: str, model: str, effort: str | None) -> BaseChatModel:
        s = self.settings
        # 재시도는 ModelRetryMiddleware 한 곳에서만 한다. SDK까지 다시 하면 횟수가 곱으로 늘어난다.
        match provider:
            case "claude-code":
                return ChatClaudeCode(
                    model=model, reasoning_effort=effort, cli=s.claude_path, cwd=s.data_dir / "claude", runtime=self.claude
                )
            case "openai":
                return init_chat_model(model, model_provider=provider, reasoning_effort=effort, use_responses_api=True, max_retries=0)
            case "anthropic" | "google_genai":
                return init_chat_model(model, model_provider=provider, reasoning_effort=effort, max_retries=0)
            case "ollama":
                return init_chat_model(model, model_provider=provider, base_url=s.ollama_base_url)
            case "compatible":
                if not s.compatible_base_url:
                    raise UnknownModel("BATON_COMPATIBLE_BASE_URL을 정해야 합니다")
                key = s.compatible_api_key.get_secret_value() or "none"
                return init_chat_model(model, model_provider="openai", base_url=s.compatible_base_url, api_key=key, max_retries=0)
            case _:
                return DemoChatModel(model=model, delay=s.demo_delay)

    def web_tools(self, spec: str) -> list[dict[str, Any]]:
        return [dict(t) for t in PROVIDERS[split_spec(spec)[0]].web_tools]

    def embeddings(self) -> Embeddings | None:
        """의미 검색에 쓸 임베딩 모델. 정하지 않았으면 None."""
        if not self.settings.embedding_model:
            return None
        from langchain.embeddings import init_embeddings

        provider, _, model = self.settings.embedding_model.partition(":")
        extra = {"base_url": self.settings.ollama_base_url} if provider == "ollama" else {}
        return init_embeddings(model, provider=provider, **extra)

    # 화면에 보여 줄 상태 ---------------------------------------

    async def catalog(self, *, fresh: bool = False) -> list[dict[str, Any]]:
        """제공자별 준비 상태와 고를 수 있는 모델."""
        async with self._looking:
            if fresh or time.monotonic() - self._looked_at > CATALOG_FOR:
                self._catalog = await asyncio.to_thread(self._look)
                self._looked_at = time.monotonic()
            return self._catalog

    def _look(self) -> list[dict[str, Any]]:
        out = []
        for p in PROVIDERS.values():
            models = _profiled(p)
            match p.id:
                case "claude-code":
                    ready, detail = self._check_claude()
                case "ollama":
                    models = self._ollama_models()
                    ready = bool(models)
                    detail = (
                        self.settings.ollama_base_url if ready else f"꺼져 있거나 받아 둔 모델이 없음 ({self.settings.ollama_base_url})"
                    )
                case "compatible":
                    ready, detail = bool(self.settings.compatible_base_url), self.settings.compatible_base_url
                case "demo":
                    models, ready, detail = ["demo:team"], True, "정해진 답을 내는 가짜 모델"
                case _:
                    ready, detail = bool(os.environ.get(p.env)), ""
            out.append(
                {"id": p.id, "name": p.name, "needs": p.needs, "ready": ready, "detail": detail, "models": models, "web": bool(p.web_tools)}
            )
        return out

    def _check_claude(self) -> tuple[bool, str]:
        cli = shutil.which(self.settings.claude_path)
        if not cli:
            return False, "설치되어 있지 않음"
        try:
            done = subprocess.run(
                [cli, "auth", "status", "--json"],
                capture_output=True,
                timeout=20,
                env=procs.child_env(),
                stdin=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if procs.WINDOWS else 0,
                check=False,
            )
            status = json.loads(done.stdout or b"{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return False, "로그인 상태를 확인하지 못함"
        if not status.get("loggedIn"):
            return False, "로그인 필요"
        return True, f"{status.get('planTier') or status.get('authMethod') or ''} 로그인됨".strip()

    def _ollama_models(self) -> list[str]:
        try:
            body = httpx.get(f"{self.settings.ollama_base_url}/api/tags", timeout=0.7).json()
            return [f"ollama:{m['name']}" for m in body.get("models", [])]
        except (httpx.HTTPError, ValueError, KeyError):
            return []


def _profiled(provider: Provider) -> list[str]:
    """LangChain 패키지에 들어 있는 모델 목록에서 도구를 쓸 수 있는 최신 모델을 고른다."""
    found = find_spec(provider.package) if provider.package else None
    if found is None or found.origin is None:
        return []
    try:
        # 패키지째 불러오면 몇 초가 걸리고, 그 사이 다른 스레드도 불러오면 서로 막힐 수 있다. 목록이 든 파일만 읽는다.
        profiles = runpy.run_path(str(Path(found.origin).parent / "data" / "_profiles.py"))["_PROFILES"]
    except (OSError, KeyError):
        return []
    usable = [
        (profile.get("release_date") or "", name)
        for name, profile in profiles.items()
        if name.startswith(provider.prefix)
        and profile.get("tool_calling")
        and profile.get("text_outputs")
        and not name[-8:].isdigit()
        and not any(word in name for word in ("preview", "image", "audio", "mythos", "healthcare", "latest"))
    ]
    return [f"{provider.id}:{name}" for _, name in sorted(usable, reverse=True)[:12]]
