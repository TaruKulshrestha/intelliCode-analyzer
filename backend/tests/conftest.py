import os
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.database import set_db
from tests.memory_db import InMemoryDatabase


@pytest.fixture(autouse=True)
def _test_env(monkeypatch):
    monkeypatch.setenv("MONGO_URL", "mongodb://localhost:27017")
    monkeypatch.setenv("DB_NAME", "test_db")
    monkeypatch.setenv("API_KEY", "test-api-key")
    monkeypatch.delenv("WORKSPACE_API_KEYS", raising=False)


@pytest.fixture
def memory_db(monkeypatch):
    db = InMemoryDatabase()
    set_db(db)

    async def _noop_connect():
        set_db(db)
        return db

    monkeypatch.setattr("app.database.connect_db", _noop_connect)
    return db


@pytest_asyncio.fixture
async def client(memory_db) -> AsyncIterator[AsyncClient]:
    from app.main import app

    app.state.limiter.enabled = False
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"X-API-Key": os.environ["API_KEY"]},
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def workspace_client(memory_db, monkeypatch) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv(
        "WORKSPACE_API_KEYS",
        '{"team-a":"key-a","team-b":"key-b"}',
    )
    monkeypatch.delenv("API_KEY", raising=False)

    from importlib import reload

    import app.core.auth as auth_module
    import app.core.workspace as workspace_module

    reload(workspace_module)
    reload(auth_module)

    from app.main import app

    app.state.limiter.enabled = False
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"X-API-Key": "key-a"},
    ) as ac:
        yield ac
