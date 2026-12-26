import hashlib
import uuid
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.requests import ensure_editable, find_request
from app.api.schemas import DocumentOut
from app.audit.log import record
from app.auth.deps import current_user, get_session, require_role
from app.db.models import Document, RunDocument, User
from app.documents.pdf import MAX_BYTES, UploadError, inspect_pdf, render_page
from app.documents.storage import load, save

MAX_DOCUMENTS = 10

router = APIRouter()


def conflict(code: str, message: str) -> HTTPException:
    return HTTPException(409, {"code": code, "message": message})


async def find_document(session: AsyncSession, document_id: uuid.UUID) -> Document:
    row = await session.get(Document, document_id)
    if row is None:
        raise HTTPException(404, "No such document")
    return row


@router.post("/requests/{request_id}/documents", status_code=201, response_model=DocumentOut)
async def upload(
    request_id: uuid.UUID,
    file: UploadFile,
    request: Request,
    user: User = Depends(require_role("requester")),
    session: AsyncSession = Depends(get_session),
):
    data = await file.read(MAX_BYTES + 1)
    try:
        pages = inspect_pdf(data)
    except UploadError as error:
        raise HTTPException(422, {"code": error.code, "message": error.message}) from error

    # Locking the request makes the count and duplicate checks hold under parallel uploads.
    row = await find_request(session, request_id, lock=True)
    await ensure_editable(session, row)
    digest = hashlib.sha256(data).hexdigest()
    if await session.scalar(
        select(Document.id).where(Document.request_id == row.id, Document.sha256 == digest)
    ):
        raise conflict("duplicate", "This file is already attached to the request")
    count = await session.scalar(
        select(func.count()).select_from(Document).where(Document.request_id == row.id)
    )
    if count >= MAX_DOCUMENTS:
        raise conflict("too_many_files", f"A request takes at most {MAX_DOCUMENTS} files")

    # The name is only ever shown to people; the file is stored under a generated one.
    filename = PurePosixPath((file.filename or "").replace("\\", "/")).name[:200] or "quote.pdf"
    document = Document(
        id=uuid.uuid4(), request_id=row.id, filename=filename, sha256=digest, pages=len(pages),
        stored_name=save(request.app.state.settings.storage_dir, data),
    )
    session.add(document)
    await record(session, event="document.uploaded", request_id=row.id, actor_id=user.id,
                 data={"document_id": str(document.id), "filename": filename, "sha256": digest})
    await session.commit()
    return document


@router.delete("/documents/{document_id}", status_code=204)
async def delete(
    document_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_role("requester")),
    session: AsyncSession = Depends(get_session),
):
    document = await find_document(session, document_id)
    row = await find_request(session, document.request_id, lock=True)
    await ensure_editable(session, row)
    if await session.scalar(select(RunDocument.id).where(RunDocument.document_id == document.id)):
        raise conflict("in_use", "A run used this document, so it is kept")
    path = request.app.state.settings.storage_dir / document.stored_name
    await session.delete(document)
    await record(session, event="document.deleted", request_id=row.id, actor_id=user.id,
                 data={"document_id": str(document_id), "filename": document.filename})
    await session.commit()
    path.unlink(missing_ok=True)


@router.get("/documents/{document_id}/file")
async def download(
    document_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    document = await find_document(session, document_id)
    data = load(request.app.state.settings.storage_dir, document.stored_name)
    return Response(
        data, media_type="application/pdf",
        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/documents/{document_id}/pages/{page}")
async def page_image(
    document_id: uuid.UUID,
    page: int,
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    document = await find_document(session, document_id)
    if not 1 <= page <= document.pages:
        raise HTTPException(404, "No such page")
    data = load(request.app.state.settings.storage_dir, document.stored_name)
    return Response(render_page(data, page), media_type="image/png")
