import uuid

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import DocumentOut, RequestIn, RequestOut, RunSummary
from app.audit.log import record
from app.auth.deps import current_user, get_session, require_role
from app.db.models import ACTIVE_RUN_STATUSES, Document, PurchaseRequest, Run, User

router = APIRouter(prefix="/requests")


async def find_request(
    session: AsyncSession, request_id: uuid.UUID, *, lock: bool = False
) -> PurchaseRequest:
    row = await session.get(PurchaseRequest, request_id, with_for_update=lock or None)
    if row is None:
        raise HTTPException(404, "No such request")
    return row


async def ensure_editable(session: AsyncSession, row: PurchaseRequest) -> None:
    if row.status == "closed":
        raise HTTPException(409, "This request is closed")
    active = await session.scalar(
        select(Run.id).where(Run.request_id == row.id, Run.status.in_(ACTIVE_RUN_STATUSES))
    )
    if active:
        raise HTTPException(409, "A run is in progress for this request")


async def describe(session: AsyncSession, row: PurchaseRequest) -> RequestOut:
    documents = await session.scalars(
        select(Document).where(Document.request_id == row.id).order_by(Document.created_at)
    )
    runs = await session.scalars(
        select(Run).where(Run.request_id == row.id).order_by(Run.created_at.desc())
    )
    columns = {
        name: getattr(row, name) for name in RequestOut.model_fields
        if name not in ("documents", "runs")
    }
    return RequestOut(
        **columns,
        documents=[DocumentOut.model_validate(d) for d in documents],
        runs=[RunSummary.model_validate(r) for r in runs],
    )


@router.post("", status_code=201, response_model=RequestOut)
async def create(
    body: RequestIn,
    user: User = Depends(require_role("requester")),
    session: AsyncSession = Depends(get_session),
):
    row = PurchaseRequest(id=uuid.uuid4(), created_by=user.id, status="draft", **body.columns())
    session.add(row)
    await record(session, event="request.created", request_id=row.id, actor_id=user.id,
                 data=body.model_dump(mode="json"))
    await session.commit()
    return await describe(session, row)


@router.get("", response_model=list[RequestOut])
async def list_requests(
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
):
    rows = await session.scalars(
        select(PurchaseRequest).order_by(PurchaseRequest.created_at.desc())
    )
    return [await describe(session, row) for row in rows]


@router.get("/{request_id}", response_model=RequestOut)
async def read(
    request_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    return await describe(session, await find_request(session, request_id))


@router.patch("/{request_id}", response_model=RequestOut)
async def update(
    request_id: uuid.UUID,
    changes: dict = Body(...),
    user: User = Depends(require_role("requester")),
    session: AsyncSession = Depends(get_session),
):
    row = await find_request(session, request_id, lock=True)
    await ensure_editable(session, row)
    current = {name: getattr(row, name) for name in RequestIn.model_fields}
    try:
        merged = RequestIn.model_validate({**current, **changes})
    except ValidationError as error:
        raise RequestValidationError(error.errors(include_context=False)) from error
    for name, value in merged.columns().items():
        setattr(row, name, value)
    await record(session, event="request.updated", request_id=row.id, actor_id=user.id,
                 data={k: merged.model_dump(mode="json").get(k) for k in changes})
    await session.commit()
    return await describe(session, row)
