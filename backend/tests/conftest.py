import os
import subprocess
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import Settings

BACKEND = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://procuremind:procuremind@127.0.0.1:5440/procuremind_test",
)


@pytest.fixture(scope="session")
async def database():
    # The schema is dropped below, so refuse anything that is not a test database.
    assert TEST_DATABASE_URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    subprocess.run(
        ["alembic", "upgrade", "head"],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": TEST_DATABASE_URL},
        check=True,
    )
    yield engine
    await engine.dispose()


@pytest.fixture
async def clean_db(database):
    from app.db import models  # noqa: F401
    from app.db.base import Base

    async with database.begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def settings(tmp_path):
    return Settings(
        database_url=TEST_DATABASE_URL,
        session_secret="test-secret",
        storage_dir=tmp_path,
        llm_mode="fake",
    )


@pytest.fixture
def llm(settings):
    """The synthetic-data model; tests swap `llm.handler` to make it misbehave."""
    from app.llm.synthetic import synthetic_llm

    return synthetic_llm(settings.synthetic_dir)


@pytest.fixture
async def app(settings, clean_db, llm):
    from app.main import create_app

    application = create_app(settings, llm)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def db_session(app):
    async with app.state.sessions() as session:
        yield session


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def users(db_session):
    from app.auth.security import hash_password
    from app.db.models import User

    made = {
        role: User(
            email=f"{role}@example.com", password_hash=hash_password(f"pw-{role}"), role=role
        )
        for role in ("requester", "approver")
    }
    db_session.add_all(made.values())
    await db_session.commit()
    return made


async def _logged_in(app, role):
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    response = await client.post(
        "/api/v1/auth/login", json={"email": f"{role}@example.com", "password": f"pw-{role}"}
    )
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["csrf"]
    return client


@pytest.fixture
async def requester_client(app, users):
    client = await _logged_in(app, "requester")
    yield client
    await client.aclose()


@pytest.fixture
async def approver_client(app, users):
    client = await _logged_in(app, "approver")
    yield client
    await client.aclose()
