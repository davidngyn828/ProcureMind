import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import current_user, get_session, require_role
from app.db.models import User
from app.domain.review import ReviewAction
from app.orchestration import service
from app.orchestration.store import jsonable
from app.reporting import report

router = APIRouter()


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_ids: list[uuid.UUID]
    check_values: bool = False  # stop to let the requester look, even if nothing is flagged


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actions: list[ReviewAction]


class ApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    document_id: uuid.UUID | None = None
    reason: str


async def describe(session: AsyncSession, run_id: uuid.UUID) -> dict:
    session.expire_all()
    return jsonable(await service.view(session, run_id))


@router.post("/requests/{request_id}/runs", status_code=201)
async def start(
    request_id: uuid.UUID,
    body: RunIn,
    request: Request,
    user: User = Depends(require_role("requester")),
    session: AsyncSession = Depends(get_session),
):
    run = await service.start_run(
        session, request_id, body.document_ids, user, check_values=body.check_values
    )
    request.app.state.runner.start(run.id)
    return await describe(session, run.id)


@router.get("/runs/{run_id}")
async def read(
    run_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    return await describe(session, run_id)


@router.post("/runs/{run_id}/review")
async def review(
    run_id: uuid.UUID,
    body: ReviewIn,
    request: Request,
    user: User = Depends(require_role("requester")),
    session: AsyncSession = Depends(get_session),
):
    if await service.submit_review(session, run_id, body.actions, user):
        request.app.state.runner.resume(run_id)
    return await describe(session, run_id)


@router.post("/runs/{run_id}/approval")
async def approve(
    run_id: uuid.UUID,
    body: ApprovalIn,
    request: Request,
    user: User = Depends(require_role("approver")),
    session: AsyncSession = Depends(get_session),
):
    await service.decide(
        session, run_id, body.decision, body.document_id, body.reason, user,
        request.app.state.today(),
    )
    request.app.state.runner.resume(run_id)
    return await describe(session, run_id)


@router.get("/runs/{run_id}/report", response_class=HTMLResponse)
async def decision_report(
    run_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    view = await describe(session, run_id)
    if not view["approval"]:
        raise service.refuse(409, "undecided", "The report is available after the decision")
    return HTMLResponse(
        await report.render(session, view),
        # Vendor text appears here, so nothing on the page may run or load.
        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"},
    )


@router.get("/runs/{run_id}/audit")
async def audit(
    run_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    await service.find_run(session, run_id)
    return await report.audit_trail(session, run_id)
