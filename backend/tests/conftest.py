"""Test configuration.

Tests run against a real PostgreSQL database (``forge_market_test``) created on demand, migrated with
Alembic (so migrations are exercised too) and truncated between tests. External APIs are replaced by
``httpx.MockTransport`` serving trimmed copies of real responses stored in tests/fixtures.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://forge:forge_local_only@db:5432/forge_market_test"
)
os.environ["SYNC_ENABLED"] = "false"
os.environ["BACKUP_DIR"] = "/tmp/forge-test-backups"

import httpx  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core import db as dbmod  # noqa: E402
from app.integrations.tkgg.client import TkggClient  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
BACKEND = Path(__file__).parent.parent


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture(scope="session")
def engine():
    url = make_url(os.environ["DATABASE_URL"])
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    eng = create_engine(url, pool_pre_ping=True)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    command.upgrade(alembic_config(url.render_as_string(hide_password=False)), "head")
    dbmod.set_engine(eng)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def clean_db(request, engine) -> Iterator[None]:
    if "no_db" in request.keywords:
        yield
        return
    with engine.begin() as conn:
        tables = conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'")
        ).scalars().all()
        if tables:
            conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db(engine) -> Iterator[Session]:
    s = dbmod.SessionLocal()
    try:
        yield s
    finally:
        s.close()


# ---------------------------------------------------------------- fake community API


class FakeApi:
    """Routes requests to fixture payloads; tests can override responses per path."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.overrides: dict[str, Callable[[httpx.Request], httpx.Response]] = {}
        self.markets = load_fixture("markets.json")
        self.recipes = load_fixture("recipes.json")
        self.overview = load_fixture("overview_us-2-113.json")
        self.history = load_fixture("history_2589.json")
        self.cross = load_fixture("cross_2589.json")

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(str(request.url))
        if path in self.overrides:
            return self.overrides[path](request)
        if path == "/api/markets":
            return httpx.Response(200, json=self.markets)
        if path == "/api/recipes":
            return httpx.Response(200, json=self.recipes)
        if path.startswith("/api/m/") and "/item/" in path:
            return httpx.Response(200, json=self.history)
        if path.startswith("/api/m/"):
            key = path.rsplit("/", 1)[-1]
            if key != "us-2-113":
                return httpx.Response(404, json={"error": "Unknown market"})
            return httpx.Response(200, json=self.overview)
        if path.startswith("/api/x/"):
            return httpx.Response(200, json=self.cross)
        return httpx.Response(404, json={"error": "not found"})

    def factory(self) -> Callable[[], TkggClient]:
        return lambda: TkggClient(base_url="https://test.local", transport=httpx.MockTransport(self.handler), max_retries=1, backoff_base=0)


@pytest.fixture
def fake_api() -> FakeApi:
    return FakeApi()


@pytest.fixture
def sync_service(fake_api, engine):
    from app.services.sync_service import SyncService, set_sync_service

    svc = SyncService(client_factory=fake_api.factory())
    set_sync_service(svc)
    yield svc
    set_sync_service(None)


@pytest.fixture
def seeded(sync_service, fake_api):
    """Database populated through the real sync pipeline using fixture payloads."""
    assert sync_service._refresh_markets_blocking("test")["status"] == "success"
    assert sync_service._refresh_recipes_blocking(True, "test")["status"] == "success"
    res = sync_service._sync_market_blocking(None, "test")
    assert res["status"] == "success", res
    return sync_service


@pytest.fixture
def client(engine, sync_service):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
