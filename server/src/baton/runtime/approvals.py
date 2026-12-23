"""사람의 답이 필요한 일: 계획 확인, 위험한 도구, 질문, 예산.

DB의 한 줄이 기준이다. `key`가 같으면 같은 요청이므로, 노드가 처음부터 다시 실행되어도 두 번 묻지 않고 이미 받은 답을 쓴다.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any, Literal

from langgraph.types import interrupt
from pydantic import BaseModel, Field

from baton.context import emit
from baton.db.pool import Db, js
from baton.domain.plan import StepSpec

if TYPE_CHECKING:
    from baton.context import RunContext

Kind = Literal["plan", "tool", "question", "budget"]


class Decision(BaseModel):
    """사용자의 답."""

    action: Literal["approve", "edit", "reject", "answer"]
    message: str = Field("", max_length=20_000, description="거절한 이유, 고칠 점, 질문의 답")
    args: dict[str, Any] | None = Field(None, description="edit: 고친 도구 인자")
    steps: list[StepSpec] | None = Field(None, description="edit: 고친 계획")
    limit: float | None = Field(None, gt=0, description="예산 승인: 새 한도(달러)")
    always: bool = Field(False, description="이 작업에서는 같은 일을 다시 묻지 않는다")


class NotPending(LookupError):
    """없거나 이미 답한 요청."""


class Approvals:
    def __init__(self, db: Db):
        self._db = db

    async def ask(self, context: RunContext, *, key: str, kind: Kind, title: str, detail: dict[str, Any]) -> Decision:
        """답을 받을 때까지 기다린다.

        다른 단계가 아직 일하고 있으면 자리에서 기다리고, 모두 멈췄으면 `interrupt()`로 그래프를 멈춰 체크포인트에 남긴다.
        그러면 서버를 껐다 켜도, 며칠 뒤에 답해도 멈춘 곳에서 이어진다.
        """
        approval_id = hashlib.sha256(f"{context.run_id}/{key}".encode()).hexdigest()[:16]
        with context.gate.seat(approval_id) as seat:  # DB를 읽기 전에 자리부터 잡아야 그 사이에 온 답을 놓치지 않는다
            # 나란히 도는 단계들이 같은 것(예산)을 동시에 물을 수 있다. 먼저 적은 쪽만 새 요청이 된다
            opened = await self._db.row(
                "insert into approvals (id, run_id, step_id, key, kind, title, detail) values (%s, %s, %s, %s, %s, %s, %s)"
                " on conflict do nothing returning id",
                (approval_id, context.run_id, context.step_id, key, kind, title, js(detail)),
            ) or await self._db.row(
                # 취소했던 작업을 이어서 하면 같은 요청이 다시 온다. 그때는 닫아 둔 줄을 다시 연다
                "update approvals set status = 'pending', decided_at = null where id = %s and status = 'cancelled' returning id",
                (approval_id,),
            )
            if opened:
                emit("approval.opened", context.step_id, id=approval_id, kind=kind, title=title, detail=detail)
            while True:
                row = await self._db.row("select status, decision from approvals where id = %s", (approval_id,))
                if row and row["status"] == "decided":
                    return Decision.model_validate(row["decision"])
                if await seat.answered():
                    continue
                # 멈춘다. 답이 오면 실행 관리자가 `Command(resume=…)`로 깨우고, 노드가 처음부터 다시 돌아 위에서 답을 읽는다.
                interrupt({"approval_id": approval_id, "kind": kind, "title": title})

    async def decide(self, approval_id: str, decision: Decision) -> list[dict[str, Any]]:
        """답을 저장하고 이 답으로 끝난 요청들을 돌려준다. `always` 면 기다리던 같은 종류의 요청도 함께 끝난다."""
        row = await self._db.row("select * from approvals where id = %s and status = 'pending'", (approval_id,))
        if row is None:
            raise NotPending("이미 답했거나 없는 요청입니다")
        grant = row["detail"].get("grant") if decision.always and decision.action == "approve" else None
        if grant:
            await self._db.run(
                "update runs set options = jsonb_set(options, '{grants}', coalesce(options->'grants', '[]') || to_jsonb(%s::text)) where id = %s",
                (grant, row["run_id"]),
            )
        return await self._db.rows(
            "update approvals set status = 'decided', decision = %s, decided_at = now()"
            " where status = 'pending' and (id = %s or (run_id = %s and detail->>'grant' = %s)) returning *",
            (js(decision.model_dump(exclude_none=True)), approval_id, row["run_id"], grant),
        )

    async def cancel(self, run_id: str) -> None:
        await self._db.run(
            "update approvals set status = 'cancelled', decided_at = now() where run_id = %s and status = 'pending'", (run_id,)
        )

    async def ask_budget_again(self, run_id: str) -> None:
        """더 쓰지 않기로 해서 멈춘 작업을 이어서 하면, 전에 한 답을 쓰지 않고 다시 묻는다."""
        await self._db.run(
            "update approvals set status = 'cancelled' where run_id = %s and kind = 'budget' and decision->>'action' <> 'approve'",
            (run_id,),
        )

    async def get(self, approval_id: str) -> dict[str, Any] | None:
        return await self._db.row("select * from approvals where id = %s", (approval_id,))

    async def pending(self) -> list[dict[str, Any]]:
        return await self._db.rows(
            "select a.*, r.title as run_title from approvals a join runs r on r.id = a.run_id"
            " where a.status = 'pending' order by a.created_at"
        )

    async def decided(self, approval_ids: list[str]) -> set[str]:
        rows = await self._db.rows("select id from approvals where id = any(%s) and status = 'decided'", (approval_ids,))
        return {r["id"] for r in rows}
