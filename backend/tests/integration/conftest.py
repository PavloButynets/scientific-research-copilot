from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import Base
from app.db.session import dispose_engine, get_sessionmaker

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def clean_db(migrated_db: None) -> AsyncIterator[None]:
    yield
    async with get_sessionmaker()() as s:
        tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
        await s.execute(text(f"TRUNCATE {tables} CASCADE"))
        await s.commit()


@pytest.fixture
async def client(migrated_db: None) -> AsyncIterator[AsyncClient]:
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
async def _dispose() -> AsyncIterator[None]:
    yield
    await dispose_engine()
