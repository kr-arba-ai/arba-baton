"""DB가 필요한 시험은 `BATON_TEST_DATABASE_URL`의 PostgreSQL에서 돈다. 없으면 건너뛴다.

시험마다 새 스키마를 만들고 끝나면 지운다. 다른 스키마는 건드리지 않는다.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from pydantic import SecretStr

from baton.config import Settings
from tests import DATABASE


def pytest_asyncio_loop_factories(config: Any, item: Any) -> dict[str, Any]:
    return {"selector": asyncio.SelectorEventLoop}  # psycopg의 비동기 연결이 요구한다(baton.cli 참고)


@pytest.fixture
async def settings(tmp_path: Path) -> AsyncIterator[Settings]:
    schema = f"baton_pytest_{secrets.token_hex(4)}"
    try:
        conn = await psycopg.AsyncConnection.connect(DATABASE, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("시험용 PostgreSQL에 연결할 수 없다(BATON_TEST_DATABASE_URL)")
    async with conn:
        yield Settings(
            database_url=SecretStr(DATABASE),
            db_schema=schema,
            data_dir=tmp_path / "data",
            default_model="demo:team",
            light_model="demo:team",
            # 시험이 진짜 모델을 부르는 일은 없어야 한다
            claude_path="no-such-program",
            codex_path="no-such-program",
            antigravity_path="no-such-program",
            strata_base_url="http://127.0.0.1:9",
            ollama_base_url="http://127.0.0.1:9",
        )
        await conn.execute(f'drop schema if exists "{schema}" cascade')
