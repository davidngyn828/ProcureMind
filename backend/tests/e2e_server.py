"""A throwaway API for browser tests: fresh database, demo users, fake model.

Run from backend/:  uv run python -m tests.e2e_server
"""

import asyncio
import os
import subprocess
import tempfile
from pathlib import Path

import uvicorn
from sqlalchemy import text

from app.config import Settings
from app.db.session import make_engine, make_sessions
from app.main import create_app
from app.seed import seed

SERVER = os.environ.get(
    "E2E_SERVER_URL", "postgresql+asyncpg://procuremind:procuremind@127.0.0.1:5440"
)
DATABASE = "procuremind_e2e"  # dropped and recreated on every run
PASSWORDS = {"requester_password": "e2e-requester", "approver_password": "e2e-approver"}


async def recreate_database() -> None:
    engine = make_engine(f"{SERVER}/postgres")
    async with engine.connect() as connection:
        connection = await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)"))
        await connection.execute(text(f"CREATE DATABASE {DATABASE}"))
    await engine.dispose()


async def add_users(url: str) -> None:
    engine = make_engine(url)
    async with make_sessions(engine)() as session:
        await seed(session, **PASSWORDS)
    await engine.dispose()


def main() -> None:
    url = f"{SERVER}/{DATABASE}"
    asyncio.run(recreate_database())
    subprocess.run(
        ["alembic", "upgrade", "head"], check=True,
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "DATABASE_URL": url, "SESSION_SECRET": "e2e"},
    )
    asyncio.run(add_users(url))
    with tempfile.TemporaryDirectory() as storage:
        settings = Settings(
            database_url=url, session_secret="e2e", storage_dir=Path(storage), llm_mode="fake"
        )
        uvicorn.run(create_app(settings), host="127.0.0.1", port=8011, log_level="warning")


if __name__ == "__main__":
    main()
