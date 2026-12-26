import secrets
import uuid

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User


async def get_session(request: Request):
    async with request.app.state.sessions() as session:
        yield session


def check_csrf(request: Request) -> None:
    """Double-submit check: the header must repeat the value stored in the session."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    expected = request.session.get("csrf", "")
    given = request.headers.get("x-csrf-token", "")
    if not expected or not secrets.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(403, "Missing or wrong CSRF token")


async def current_user(request: Request, session: AsyncSession = Depends(get_session)) -> User:
    user_id = request.session.get("user_id")
    user = await session.get(User, uuid.UUID(user_id)) if user_id else None
    if user is None:
        raise HTTPException(401, "Sign in first")
    check_csrf(request)
    return user


def require_role(*roles: str):
    async def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Your role cannot do this")
        return user

    return check
