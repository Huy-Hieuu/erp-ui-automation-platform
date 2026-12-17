import os
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import psycopg
import pytest
import uvicorn
from fastapi import FastAPI
from psycopg import conninfo, sql

from core.db import Pool, create_pool
from core.migrate import migrate

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://erp:erp@localhost:5433/erp_automation_test"
)


def _ensure_database(url: str) -> bool:
    info = conninfo.conninfo_to_dict(url)
    name = info.pop("dbname")
    admin = conninfo.make_conninfo(**{**info, "dbname": "postgres"})
    try:
        with psycopg.connect(admin, autocommit=True, connect_timeout=3) as conn:
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    except psycopg.OperationalError:
        return False
    return True


@pytest.fixture(scope="session")
async def db_url() -> str:
    if not _ensure_database(TEST_DB_URL):
        if os.environ.get("CI"):
            pytest.fail(f"PostgreSQL not reachable at {TEST_DB_URL}")
        pytest.skip("PostgreSQL not reachable (run `make db` or set TEST_DATABASE_URL)")
    await migrate(TEST_DB_URL)
    return TEST_DB_URL


@pytest.fixture(scope="session")
async def pool(db_url: str) -> AsyncIterator[Pool]:
    p = create_pool(db_url, max_size=20)
    await p.open(wait=True)
    yield p
    await p.close()


@pytest.fixture
async def db(pool: Pool) -> Pool:
    """A clean database (registered names from migrations are kept)."""
    async with pool.connection() as conn:
        await conn.execute(
            "TRUNCATE applications, shareholders, documents, jobs, robot_checkpoints, robot_steps,"
            " robot_workers, audit_events CASCADE"
        )
    return pool


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _ThreadedServer(uvicorn.Server):
    def install_signal_handlers(self) -> None:  # running outside the main thread
        pass


@dataclass
class MockErp:
    url: str
    app: FastAPI

    def chaos(self, **changes: object) -> None:
        httpx.post(f"{self.url}/__chaos", json=changes).raise_for_status()

    def registrations(self) -> list[dict]:
        return httpx.get(f"{self.url}/__test/registrations").json()


@pytest.fixture(scope="session")
def mock_erp_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[MockErp]:
    os.environ.setdefault("ERP_LATENCY_MS_MIN", "0")
    os.environ.setdefault("ERP_LATENCY_MS_MAX", "20")
    from mock_erp.app import create_app

    app = create_app(Path(tmp_path_factory.mktemp("erp")) / "erp.sqlite3", test_hooks=True)
    port = _free_port()
    server = _ThreadedServer(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("mock ERP did not start")
        time.sleep(0.05)
    yield MockErp(f"http://127.0.0.1:{port}", app)
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def mock_erp(mock_erp_server: MockErp) -> MockErp:
    httpx.post(f"{mock_erp_server.url}/__test/reset").raise_for_status()
    mock_erp_server.chaos(latency_ms_min=0, latency_ms_max=20, slow_commit_ms=3000)
    return mock_erp_server
