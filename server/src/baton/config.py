"""환경 설정. 값은 환경변수와 저장소 루트의 `.env`에서 읽는다."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(os.environ.get("BATON_HOME") or Path(__file__).resolve().parents[3])
ENV_FILE = ROOT / ".env"

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    """이름 앞에 `BATON_`을 붙인 환경변수로 바꾼다. 예: `BATON_PORT=9000`."""

    model_config = SettingsConfigDict(env_prefix="BATON_", extra="ignore")

    database_url: SecretStr = SecretStr("postgresql://localhost:5432/postgres")
    db_schema: str = Field("baton", pattern=r"^[a-z_][a-z0-9_]{0,62}$")
    db_pool_size: int = Field(12, ge=2, le=100)

    host: str = "127.0.0.1"
    port: int = 18470
    access_token: SecretStr = SecretStr("")  # 다른 컴퓨터에서 접속하게 할 때 꼭 정해야 하는 키
    allowed_hosts: list[str] = []  # 리버스 프록시 등으로 다른 이름으로 들어올 때 더할 이름
    data_dir: Path = ROOT / "data"
    web_dir: Path = ROOT / "web" / "dist"

    # 모델은 `제공자:모델`로 적는다. 제공자는 llm/registry.py 참고.
    default_model: str = "claude-code:claude-opus-5-6"
    light_model: str = "claude-code:claude-haiku-5-5"
    fallback_models: str = ""
    effort: Effort = "medium"
    compatible_base_url: str = ""
    compatible_api_key: SecretStr = SecretStr("")
    ollama_base_url: str = "http://127.0.0.1:11434"

    max_runs: int = Field(4, ge=1, le=32)  # 동시에 돌릴 작업 수. 승인을 기다리며 멈춘 작업은 세지 않는다

    # 구독으로 쓰는 CLI의 이름이나 경로
    claude_path: str = "claude"
    codex_path: str = "codex"
    antigravity_path: str = "agy"
    cli_max_sessions: int = Field(6, ge=1, le=32)  # CLI마다 한꺼번에 열어 둘 대화 수

    # 의미 검색에 쓸 임베딩(선택). 비어 있으면 낱말 검색만 한다.
    embedding_model: str = ""

    demo_delay: float = Field(0.02, ge=0, le=1)
    log_level: str = "INFO"

    @field_validator("data_dir", "web_dir")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value if value.is_absolute() else (ROOT / value).resolve()

    @property
    def workspaces(self) -> Path:
        return self.data_dir / "workspaces"

    @property
    def uploads(self) -> Path:
        return self.data_dir / "uploads"


@lru_cache
def get_settings() -> Settings:
    """`.env`를 먼저 환경변수로 올린다. LangChain 연동 패키지가 `ANTHROPIC_API_KEY` 등을 환경변수에서 찾기 때문이다."""
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False, encoding="utf-8")
    return Settings()
