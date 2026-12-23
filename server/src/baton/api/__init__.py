"""HTTP API. 화면이 하는 일은 모두 여기에 있는 주소로 할 수 있다(`/api/docs`)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.routing import APIRoute

from baton.api import agents, approvals, evals, knowledge, mcp, runs, system, wiki

routers: list[APIRouter] = [
    runs.router,
    approvals.router,
    knowledge.router,
    wiki.router,
    agents.router,
    mcp.router,
    evals.router,
    system.router,
]

for _router in routers:
    for _route in _router.routes:
        if isinstance(_route, APIRoute):  # 설명(docstring)의 첫 문장을 API 문서의 제목으로 쓴다
            _route.summary, _, _route.description = _route.description.partition(". ")
            _route.summary = _route.summary.removesuffix(".")
