"""Create the two demo accounts: python -m app.seed"""

import asyncio
import os
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import hash_password
from app.config import Settings
from app.db.models import User
from app.db.session import make_engine, make_sessions


async def seed(session: AsyncSession, *, requester_password: str, approver_password: str) -> None:
    for role, password in (("requester", requester_password), ("approver", approver_password)):
        email = f"{role}@example.com"
        if not await session.scalar(select(User).where(User.email == email)):
            session.add(User(email=email, password_hash=hash_password(password), role=role))
    await session.commit()


async def main() -> None:
    passwords = {
        f"{role}_password": os.environ.get(f"SEED_{role.upper()}_PASSWORD")
        for role in ("requester", "approver")
    }
    if not all(passwords.values()):
        sys.exit("Set SEED_REQUESTER_PASSWORD and SEED_APPROVER_PASSWORD")
    engine = make_engine(Settings().database_url)
    async with make_sessions(engine)() as session:
        await seed(session, **passwords)
    await engine.dispose()
    print("Seeded requester@example.com and approver@example.com")


if __name__ == "__main__":
    asyncio.run(main())
