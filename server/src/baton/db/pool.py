"""psycopg 3 연결 풀. LangGraph 체크포인터와 이 앱이 같은 풀을 쓴다."""

from __future__ import annotations

from typing import Any

import orjson
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from baton.config import Settings

Pool = AsyncConnectionPool[AsyncConnection[DictRow]]


def connection_kwargs(settings: Settings) -> dict[str, Any]:
    """`autocommit`과 `dict_row`는 LangGraph 체크포인터가 요구한다.

    `search_path`에 이 앱의 스키마만 넣는다. 같은 DB를 쓰는 다른 앱의 표를 이름이 같다는 이유로 건드리는 일을 막는다.
    """
    return {
        "autocommit": True,
        "row_factory": dict_row,
        "options": f"-c search_path={settings.db_schema}",
        "application_name": "baton",
    }


def create_pool(settings: Settings) -> Pool:
    return AsyncConnectionPool(
        conninfo=settings.database_url.get_secret_value(),
        kwargs=connection_kwargs(settings),
        min_size=1,
        max_size=settings.db_pool_size,
        open=False,
        timeout=15,
        name="baton",
    )


def clean(value: Any) -> Any:
    """PostgreSQL은 글자 `\\x00`을 저장하지 못한다. 명령 출력에 섞여 들어올 수 있어 저장 전에 뺀다."""
    if isinstance(value, str):
        return value.replace("\x00", "") if "\x00" in value else value
    if isinstance(value, dict):
        return {clean(str(k)): clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [clean(v) for v in value]
    return value


def _dumps(value: Any) -> bytes:
    raw = orjson.dumps(value, default=str, option=orjson.OPT_NON_STR_KEYS)
    return orjson.dumps(clean(orjson.loads(raw))) if b"\\u0000" in raw else raw


def js(value: Any) -> Jsonb:
    """jsonb 열에 넣을 값."""
    return Jsonb(value, dumps=_dumps)


class Db:
    """SQL을 직접 쓰는 얇은 도우미. 저장소(repo) 클래스들이 이것만 알면 된다."""

    def __init__(self, pool: Pool, vector_schema: str | None = None):
        self.pool = pool
        self.vector_schema = vector_schema

    async def rows(self, sql: str, args: Any = None) -> list[dict[str, Any]]:
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, args)
            return await cur.fetchall()

    async def row(self, sql: str, args: Any = None) -> dict[str, Any] | None:
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, args)
            return await cur.fetchone()

    async def value(self, sql: str, args: Any = None) -> Any:
        row = await self.row(sql, args)
        return next(iter(row.values())) if row else None

    async def run(self, sql: str, args: Any = None) -> int:
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, args)
            return cur.rowcount

    async def many(self, sql: str, args: list[Any]) -> None:
        if not args:
            return
        async with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            await cur.executemany(sql, args)
