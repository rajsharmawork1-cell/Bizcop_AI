from app.db.urls import to_async_database_url, to_sync_database_url


def test_render_postgres_urls_use_expected_drivers() -> None:
    render_url = "postgres://user:password@host/database"
    postgres_url = "postgresql://user:password@host/database"
    async_url = "postgresql+asyncpg://user:password@host/database"

    assert to_async_database_url(render_url) == async_url
    assert to_async_database_url(postgres_url) == async_url
    assert to_sync_database_url(async_url) == "postgresql+psycopg2://user:password@host/database"
    assert to_sync_database_url(render_url) == "postgresql+psycopg2://user:password@host/database"
    assert to_sync_database_url("sqlite+aiosqlite:///./app.db") == "sqlite:///./app.db"
