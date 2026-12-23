"""사용자의 답을 기다리는 일."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from baton.api.deps import App
from baton.runtime.approvals import Decision

router = APIRouter(prefix="/api/approvals", tags=["승인"])


@router.get("")
async def list_pending(app: App) -> list[dict[str, Any]]:
    """답을 기다리는 일."""
    return await app.services.approvals.pending()


@router.post("/{approval_id}", status_code=204)
async def decide(app: App, approval_id: str, body: Decision) -> None:
    """허락, 고쳐서 허락, 거절, 대답."""
    await app.manager.decide(approval_id, body)
