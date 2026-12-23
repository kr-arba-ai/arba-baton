"""브라우저 시험(`web/e2e`)이 쓰는 서버: 데모 모델, Strata 흉내, 시험용 DB의 전용 스키마, 빈 폴더.

`uv run python -m tests.e2e_server <포트>`. Playwright가 켜고 끄는데, Windows에서는 뒷정리할 틈 없이 꺼진다.
그래서 지난 시험이 남긴 것은 다음에 켤 때 지운다.
"""

import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import psycopg
import uvicorn

from tests import DATABASE
from tests.fake_strata import KEY, FakeStrata

SCHEMA = "baton_e2e"


def main() -> None:
    port = int(sys.argv[1])
    strata = uvicorn.Server(uvicorn.Config(FakeStrata().app, port=port + 1, log_config=None))
    threading.Thread(target=strata.run, daemon=True).start()
    home = Path(tempfile.gettempdir()) / SCHEMA
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(exist_ok=True)
    with psycopg.connect(DATABASE, autocommit=True) as conn:
        conn.execute(f"drop schema if exists {SCHEMA} cascade")
    os.environ.setdefault("BATON_WEB_DIR", str(Path(__file__).parents[2] / "web" / "dist"))  # 다른 곳에 빌드한 화면도 볼 수 있다
    os.environ |= {
        "BATON_HOME": str(home),  # 저장소의 .env를 읽지 않는다
        "BATON_DATABASE_URL": DATABASE,
        "BATON_DB_SCHEMA": SCHEMA,
        "BATON_PORT": str(port),
        "BATON_DEFAULT_MODEL": "demo:team",
        "BATON_LIGHT_MODEL": "demo:team",
        "BATON_DEMO_DELAY": "0.004",
        "BATON_CLAUDE_PATH": "no-such-program",  # 시험이 진짜 모델을 부르는 일은 없어야 한다
        "BATON_CODEX_PATH": "no-such-program",
        "BATON_ANTIGRAVITY_PATH": "no-such-program",
        "BATON_STRATA_BASE_URL": f"http://127.0.0.1:{port + 1}/v1",
        "BATON_STRATA_API_KEY": KEY,
        "BATON_OLLAMA_BASE_URL": "http://127.0.0.1:9",
    }
    sys.argv[1:] = ["serve"]

    from baton.cli import main as serve  # 설정은 불러올 때 읽으므로 환경변수를 정한 뒤에 불러온다

    serve()


if __name__ == "__main__":
    main()
