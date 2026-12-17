"""Apply SQL migrations in `db/migrations` exactly once each, in file-name order.

Run: `python -m core.migrate`. Safe to run concurrently: an advisory lock serialises runners.
"""

import asyncio
import logging
from pathlib import Path

from core.db import connect
from core.logging import configure_logging

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "db" / "migrations"
_LOCK_ID = 727_001

log = logging.getLogger("migrate")


async def migrate(dsn: str | None = None) -> list[str]:
    applied: list[str] = []
    async with await connect(dsn) as conn:
        await conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_ID,))
        try:
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
            )
            done = {
                r["name"]
                for r in await (await conn.execute("SELECT name FROM schema_migrations")).fetchall()
            }
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if path.name in done:
                    continue
                async with conn.transaction():
                    await conn.execute(path.read_text())
                    await conn.execute(
                        "INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,)
                    )
                applied.append(path.name)
                log.info("applied migration %s", path.name)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_ID,))
    return applied


if __name__ == "__main__":
    configure_logging()
    asyncio.run(migrate())
