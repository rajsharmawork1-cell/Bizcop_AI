from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.urls import to_async_database_url

settings = get_settings()
_IS_SQLITE = settings.DATABASE_URL.startswith("sqlite")


class _SyncConnProxy:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    async def run_sync(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        return fn(self._conn, *args, **kwargs)


class _SyncBeginContext:
    def __init__(self, sync_engine: Any) -> None:
        self._engine = sync_engine
        self._ctx: Any = None

    async def __aenter__(self) -> _SyncConnProxy:
        self._ctx = self._engine.begin()
        conn = self._ctx.__enter__()
        return _SyncConnProxy(conn)

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._ctx is not None:
            self._ctx.__exit__(exc_type, exc, tb)


class SyncToAsyncEngine:
    """Async-compatible wrapper around a synchronous SQLAlchemy engine for local SQLite."""

    def __init__(self, sync_engine: Any) -> None:
        self._engine = sync_engine

    def begin(self) -> _SyncBeginContext:
        return _SyncBeginContext(self._engine)

    async def dispose(self) -> None:
        self._engine.dispose()


class SyncToAsyncSession:
    """Async-compatible wrapper around SQLAlchemy Session so SQLite runs reliably on Windows."""

    def __init__(self, sync_session: Session) -> None:
        self._session = sync_session

    def add(self, instance: Any) -> None:
        self._session.add(instance)

    def add_all(self, instances: Any) -> None:
        self._session.add_all(instances)

    async def execute(self, statement: Any, params: Any = None) -> Any:
        if params is not None:
            return self._session.execute(statement, params)
        return self._session.execute(statement)

    async def flush(self) -> None:
        self._session.flush()

    async def commit(self) -> None:
        self._session.commit()

    async def rollback(self) -> None:
        self._session.rollback()

    async def delete(self, instance: Any) -> None:
        self._session.delete(instance)

    async def refresh(self, instance: Any) -> None:
        self._session.refresh(instance)

    async def close(self) -> None:
        self._session.close()

    async def __aenter__(self) -> "SyncToAsyncSession":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if exc_type is not None:
            self._session.rollback()
        self._session.close()


if _IS_SQLITE:
    sync_url = settings.DATABASE_URL.replace("sqlite+aiosqlite:///", "sqlite:///")
    _sync_engine = create_engine(
        sync_url,
        echo=False,
        future=True,
        poolclass=NullPool,
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(_sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()
    _SyncSessionFactory = sessionmaker(
        bind=_sync_engine,
        expire_on_commit=False,
        autoflush=False,
    )
    engine: AsyncEngine | SyncToAsyncEngine = SyncToAsyncEngine(_sync_engine)

    def AsyncSessionLocal() -> SyncToAsyncSession:
        return SyncToAsyncSession(_SyncSessionFactory())

else:
    engine = create_async_engine(
        to_async_database_url(settings.DATABASE_URL),
        echo=False,
        future=True,
    )
    AsyncSessionLocal = async_sessionmaker(  # type: ignore[misc]
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def get_db() -> AsyncGenerator[AsyncSession | SyncToAsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
