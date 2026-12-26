from contextlib import asynccontextmanager
from datetime import date

from fastapi import APIRouter, FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from starlette.middleware.sessions import SessionMiddleware

from app import logs
from app.api import auth, documents, requests, runs
from app.config import Settings
from app.db.session import make_engine, make_sessions
from app.llm.anthropic_client import AnthropicLLM
from app.llm.client import LLMClient
from app.llm.synthetic import synthetic_llm
from app.orchestration.graph import Deps, build_graph
from app.orchestration.runner import Runner


def create_app(settings: Settings, llm: LLMClient | None = None) -> FastAPI:
    logs.configure()
    engine = make_engine(settings.database_url)
    sessions = make_sessions(engine)
    if llm is None:
        llm = (
            synthetic_llm(settings.synthetic_dir)
            if settings.llm_mode == "fake"
            else AnthropicLLM(settings)
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # The checkpointer uses psycopg, the application uses asyncpg.
        pool = AsyncConnectionPool(
            settings.database_url.replace("+asyncpg", ""),
            kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
            open=False,
        )
        await pool.open()
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        deps = Deps(sessions, llm, settings.storage_dir, lambda: app.state.today())
        app.state.runner = Runner(build_graph(deps, saver), sessions)
        await app.state.runner.recover()
        try:
            yield
        finally:
            await app.state.runner.shutdown()
            await pool.close()
            await engine.dispose()

    app = FastAPI(title="ProcureMind", lifespan=lifespan)
    app.state.settings = settings
    app.state.sessions = sessions
    app.state.today = date.today
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        same_site="lax",
        https_only=settings.cookie_secure,
    )

    api = APIRouter(prefix="/api/v1")

    @api.get("/health")
    async def health():
        return {"status": "ok"}

    for module in (auth, requests, documents, runs):
        api.include_router(module.router)
    app.include_router(api)
    return app
