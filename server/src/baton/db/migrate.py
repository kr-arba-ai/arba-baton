"""DB 준비: 스키마를 만들고 `migrations/*.sql`을 번호 순서대로 한 번씩만 적용한다."""

from __future__ import annotations

import hashlib
import logging
from importlib.resources import files
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres.aio import AsyncPostgresStore
from psycopg import AsyncConnection, sql

from baton.config import Settings
from baton.db.pool import connection_kwargs

log = logging.getLogger(__name__)

LOCK_KEY = 7218470  # 서버 두 개가 동시에 켜져도 한쪽만 적용하게 하는 잠금 번호


class MigrationError(RuntimeError):
    """이미 적용한 SQL 파일의 내용이 바뀌었을 때."""


def _scripts() -> list[tuple[str, str]]:
    folder = files("baton.db") / "migrations"
    found = [(f.name, f.read_text("utf-8")) for f in folder.iterdir() if f.name.endswith(".sql")]
    return sorted(found)


async def find_vector_schema(conn: AsyncConnection[Any]) -> str | None:
    """pgvector 확장이 설치된 스키마. 없으면 None."""
    cur = await conn.execute(
        "select n.nspname from pg_extension e join pg_namespace n on n.oid = e.extnamespace where e.extname = 'vector'"
    )
    row = await cur.fetchone()
    return row["nspname"] if row else None


async def migrate(settings: Settings) -> list[str]:
    """적용한 파일 이름들을 돌려준다. 이미 최신이면 빈 목록."""
    schema = sql.Identifier(settings.db_schema)
    applied: list[str] = []
    async with await AsyncConnection.connect(settings.database_url.get_secret_value(), **connection_kwargs(settings)) as conn:
        await conn.execute("select pg_advisory_lock(%s)", (LOCK_KEY,))
        try:
            await conn.execute(sql.SQL("create schema if not exists {}").format(schema))
            await conn.execute(
                "create table if not exists schema_migrations ("
                " name text primary key, checksum text not null, applied_at timestamptz not null default now())"
            )
            cur = await conn.execute("select name, checksum from schema_migrations")
            done = {r["name"]: r["checksum"] for r in await cur.fetchall()}
            for name, script in _scripts():
                checksum = hashlib.sha256(script.replace("\r\n", "\n").encode()).hexdigest()
                if name in done:
                    if done[name] != checksum:
                        raise MigrationError(f"{name}은 이미 적용된 뒤 내용이 바뀌었습니다. 새 번호의 파일을 추가하세요.")
                    continue
                async with conn.transaction():
                    await conn.execute(script)
                    await conn.execute("insert into schema_migrations(name, checksum) values (%s, %s)", (name, checksum))
                applied.append(name)
                log.info("DB 변경 적용: %s", name)
            # LangGraph의 표는 LangGraph가 직접 관리한다(버전이 올라가면 스스로 바꾼다).
            await AsyncPostgresSaver(conn).setup()
            await AsyncPostgresStore(conn).setup()
            if vector := await find_vector_schema(conn):
                # 차원을 정하지 않은 vector 열이라 임베딩 모델을 바꿔도 표를 다시 만들 필요가 없다.
                await conn.execute(
                    sql.SQL("alter table chunks add column if not exists embedding {}.vector").format(sql.Identifier(vector))
                )
        finally:
            await conn.execute("select pg_advisory_unlock(%s)", (LOCK_KEY,))
    return applied
