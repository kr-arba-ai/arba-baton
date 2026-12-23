"""웹 서버. API, 실시간 전송, MCP 서버, 화면(빌드한 React)을 한 주소에서 연다."""

from __future__ import annotations

import asyncio
import hmac
import logging
import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

import baton
from baton.api import routers
from baton.api.deps import clear_uploads
from baton.config import Settings, get_settings
from baton.container import Container, open_container
from baton.guard.langsmith import mask_exports
from baton.knowledge.wiki import WikiError
from baton.llm.registry import UnknownModel
from baton.mcp_server import build_mcp
from baton.runtime.approvals import NotPending
from baton.runtime.manager import BadPlan, Busy, NotFound
from baton.tools.web import Unreadable
from baton.workspace import WorkspaceError, media_type

log = logging.getLogger(__name__)

LOCAL = {"localhost", "127.0.0.1", "::1"}
COOKIE = "baton_token"
OPEN = {"/api/login", "/api/health"}  # 키 없이 부를 수 있는 곳

# 라우터가 던지는 우리 오류를 HTTP 상태로 바꾼다
STATUS: dict[type[Exception], int] = {
    NotFound: 404,
    Busy: 409,
    NotPending: 409,
    BadPlan: 422,
    UnknownModel: 422,
    WorkspaceError: 400,
    WikiError: 409,
    Unreadable: 422,
}


class UnsafeHost(RuntimeError):
    """바깥에서 접속할 수 있는데 키가 없다."""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    token = settings.access_token.get_secret_value()
    if settings.host not in LOCAL and not token:
        raise UnsafeHost("다른 컴퓨터에서 접속하게 하려면 .env에 BATON_ACCESS_TOKEN을 정하세요")

    def container() -> Container:
        return cast(Container, app.state.container)

    mcp_app = build_mcp(container).http_app(path="/mcp", stateless_http=True)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(clear_uploads, settings.uploads)
        if mask_exports():
            log.info("LangSmith에도 기록을 남깁니다. 개인정보는 가려서 보냅니다")
        async with open_container(settings) as opened, mcp_app.lifespan(mcp_app):
            app.state.container = opened
            await opened.manager.recover()
            await opened.evals.recover()
            yield

    app = FastAPI(
        title="바톤 API",
        version=baton.__version__,
        lifespan=lifespan,
        docs_url=None,  # `_serve_web`이 연다
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    for router in routers:
        app.include_router(router)
    _serve_login(app, token)
    app.router.routes.extend(mcp_app.routes)
    for error in STATUS:
        app.add_exception_handler(error, _explain)
    _serve_web(app, settings.web_dir)
    app.add_middleware(Guard, token=token, hosts=LOCAL | {settings.host, *settings.allowed_hosts})
    return app


async def _explain(_: Request, error: Exception) -> JSONResponse:
    body: dict[str, Any] = {"detail": str(error)}
    if isinstance(error, BadPlan):
        body["problems"] = error.problems
    return JSONResponse(body, STATUS[type(error)])


def _serve_login(app: FastAPI, token: str) -> None:
    @app.post("/api/login", status_code=204, tags=["시스템"], summary="접속 키를 확인하고 쿠키를 준다")
    async def login(response: Response, given: str = Body(embed=True, alias="token")) -> None:
        """키를 정하지 않은 서버(이 PC에서만 열린)에는 필요 없다."""
        if not _same(given, token):
            await asyncio.sleep(1)  # 마구 넣어 보기 어렵게
            raise HTTPException(401, "키가 맞지 않습니다")
        response.set_cookie(COOKIE, _pass(token), max_age=30 * 24 * 3600, httponly=True, samesite="strict")


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _pass(token: str) -> str:
    """쿠키에 넣을 값. 쿠키가 새어도 키 자체는 알 수 없다."""
    return hmac.new(token.encode(), b"baton-cookie", sha256).hexdigest()


def _serve_web(app: FastAPI, folder: Path) -> None:
    # Windows는 파일 형식을 레지스트리에서 읽는다. 다른 프로그램이 .js를 text/plain으로 바꿔 둔 PC에서는 브라우저가
    # 화면의 코드를 실행하지 않으므로, 파이썬이 아는 값으로 되돌린다
    for suffix in (".js", ".css", ".svg"):
        mimetypes.add_type(media_type(f"x{suffix}"), suffix)
    app.mount("/assets", StaticFiles(directory=folder / "assets", check_dir=False), name="assets")

    def html(name: str) -> FileResponse | HTMLResponse:
        if not (folder / name).exists():
            return HTMLResponse(
                "<p>화면을 아직 빌드하지 않았습니다. <code>web</code> 폴더에서 <code>npm run build</code>를 실행하세요.</p>", 503
            )
        return FileResponse(folder / name, headers={"Cache-Control": "no-cache"})

    @app.get("/api/docs", include_in_schema=False, response_model=None)
    def docs() -> FileResponse | HTMLResponse:
        return html("api-docs.html")

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    def page(path: str) -> FileResponse | HTMLResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "없는 주소입니다")
        file = (folder / path).resolve()
        if path and folder.resolve() in file.parents and file.is_file():
            return FileResponse(file)
        return html("index.html")


class Guard:
    """이 PC의 브라우저를 속여 들어오는 요청을 막는다.

    이 앱은 명령을 실행할 수 있다. 그래서 사용자가 띄워 둔 다른 웹 사이트가 몰래 요청을 보내거나(CSRF), 자기 도메인을
    127.0.0.1로 돌려 읽어 가는(DNS rebinding) 일을 막아야 한다. Host는 아는 이름만, Origin은 이 앱 자신만 받는다.
    """

    def __init__(self, app: ASGIApp, *, token: str, hosts: set[str]):
        self._app, self._token, self._hosts = app, token, hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if problem := self._problem(scope, headers):
            await JSONResponse({"detail": problem[1]}, problem[0])(scope, receive, send)
            return

        async def protected(message: Any) -> None:
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message["headers"]}
                message["headers"] = [*message["headers"], *((k, v) for k, v in PROTECTION if k not in names)]
            await send(message)

        await self._app(scope, receive, protected)

    def _problem(self, scope: Scope, headers: Headers) -> tuple[int, str] | None:
        host = headers.get("host", "")
        if urlsplit(f"//{host}").hostname not in self._hosts:
            return 421, "허용하지 않은 주소로 들어온 요청입니다. 필요하면 BATON_ALLOWED_HOSTS에 더하세요"
        origin = headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != host:
            return 403, "다른 사이트에서 보낸 요청은 받지 않습니다"
        if self._token and scope["path"].startswith(("/api", "/mcp")) and scope["path"] not in OPEN:
            cookie = SimpleCookie(headers.get("cookie", "")).get(COOKIE)
            bearer = headers.get("authorization", "").removeprefix("Bearer ")
            if not _same(bearer, self._token) and not (cookie and _same(cookie.value, _pass(self._token))):
                return 401, "접속 키가 필요합니다"
        return None


# 응답에 이미 있는 머리글은 바꾸지 않는다(작업 파일은 더 엄한 sandbox를 따로 붙인다)
PROTECTION = [
    (
        b"content-security-policy",
        b"default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
        b"worker-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'self'",
    ),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
]
