"""명령줄: `baton serve`, `baton migrate`, `baton doctor`."""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from collections.abc import Coroutine
from typing import Any

import psycopg
import uvicorn

from baton.config import ENV_FILE, Settings, get_settings
from baton.db.migrate import MigrationError, find_vector_schema, migrate
from baton.db.pool import connection_kwargs


def main() -> None:
    parser = argparse.ArgumentParser(prog="baton", description="LangGraph로 만든 멀티 에이전트 오케스트레이터")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="서버를 켠다")
    commands.add_parser("migrate", help="DB에 필요한 표를 만든다(서버를 켜면 저절로 한다)")
    commands.add_parser("doctor", help="돌리는 데 필요한 것이 갖춰졌는지 확인한다")
    command = parser.parse_args().command

    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        sys.exit(_run({"serve": _serve, "migrate": _migrate, "doctor": _doctor}[command](settings)))
    except KeyboardInterrupt:
        sys.exit(0)
    except (psycopg.OperationalError, MigrationError) as error:
        sys.exit(f"DB를 준비하지 못했습니다. {ENV_FILE}의 BATON_DATABASE_URL을 확인하세요.\n{error}")


def _run(work: Coroutine[Any, Any, int]) -> int:
    """psycopg의 비동기 연결은 Windows의 기본 이벤트 루프(Proactor)에서 돌지 않는다."""
    return asyncio.run(work, loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None)


async def _serve(settings: Settings) -> int:
    from baton.app import UnsafeHost, create_app

    try:
        app = create_app(settings)
    except UnsafeHost as error:
        print(error, file=sys.stderr)
        return 1
    config = uvicorn.Config(app, host=settings.host, port=settings.port, log_config=None, access_log=False, timeout_graceful_shutdown=3)
    server = uvicorn.Server(config)
    await server.serve()
    return 0 if server.started else 1


async def _migrate(settings: Settings) -> int:
    applied = await migrate(settings)
    print(f"적용함: {', '.join(applied)}" if applied else "이미 최신입니다")
    return 0


async def _doctor(settings: Settings) -> int:
    from baton.llm.bge import BgeM3
    from baton.llm.registry import ModelRegistry

    ok = True

    def line(good: bool, name: str, detail: str, *, needed: bool = True) -> None:
        nonlocal ok
        ok = ok and (good or not needed)
        print(f"{'✓' if good else '✗' if needed else '-'} {name}: {detail}")

    line(ENV_FILE.exists(), ".env", str(ENV_FILE) if ENV_FILE.exists() else f"{ENV_FILE}이 없어 환경변수만 봅니다", needed=False)
    try:
        url = settings.database_url.get_secret_value()
        async with await psycopg.AsyncConnection.connect(url, connect_timeout=5, **connection_kwargs(settings)) as conn:
            version = conn.info.server_version // 10000
            line(
                version >= 14,
                "PostgreSQL",
                f"{version} ({conn.info.host}:{conn.info.port}/{conn.info.dbname}, 스키마 {settings.db_schema})",
            )
            vector = await find_vector_schema(conn)
            line(bool(vector), "pgvector", "있음" if vector else "없음. 낱말 검색만 합니다", needed=False)
    except psycopg.OperationalError as error:
        line(False, "PostgreSQL", str(error).strip().splitlines()[0])
    line((settings.web_dir / "index.html").exists(), "화면", str(settings.web_dir))
    models = ModelRegistry(settings)
    if isinstance(found := models.embeddings(), BgeM3):
        line(found.downloaded, "bge-m3", str(found.folder) if found.downloaded else "처음 쓸 때 585MB를 받습니다", needed=False)
    for provider in await models.catalog():
        line(
            provider["ready"],
            provider["name"],
            provider["detail"] or ("준비됨" if provider["ready"] else f"{provider['needs']} 필요"),
            needed=False,
        )
    return 0 if ok else 1


if __name__ == "__main__":
    main()
