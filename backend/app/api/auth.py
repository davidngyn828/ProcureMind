import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import current_user, get_session
from app.auth.security import hash_password, verify_password
from app.db.models import User

router = APIRouter(prefix="/auth")

# Verified against when the email is unknown, so both failures take the same time.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


class Credentials(BaseModel):
    email: str
    password: str


def _describe(user: User) -> dict:
    return {"id": str(user.id), "email": user.email, "role": user.role}


@router.post("/login")
async def login(
    body: Credentials,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    user = await session.scalar(select(User).where(User.email == body.email))
    if not verify_password(body.password, user.password_hash if user else _DUMMY_HASH) or not user:
        raise HTTPException(401, "Wrong email or password")
    token = secrets.token_urlsafe(32)
    request.session.clear()
    request.session.update(user_id=str(user.id), csrf=token)
    secure = request.app.state.settings.cookie_secure
    response.set_cookie("csrf", token, samesite="lax", secure=secure)
    return _describe(user)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, user: User = Depends(current_user)):
    request.session.clear()
    response.delete_cookie("csrf")


@router.get("/me")
async def me(user: User = Depends(current_user)):
    return _describe(user)
