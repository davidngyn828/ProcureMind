from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine


def make_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url)


def make_sessions(engine: AsyncEngine):
    return async_sessionmaker(engine, expire_on_commit=False)
