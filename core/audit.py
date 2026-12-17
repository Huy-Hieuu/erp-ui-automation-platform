from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from core.db import Conn


async def record(
    conn: Conn,
    actor: str,
    action: str,
    application_id: UUID | None,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an audit event. The table rejects UPDATE and DELETE at the database level.

    `details` must never contain personal data: store references, counts and outcomes only.
    """
    await conn.execute(
        "INSERT INTO audit_events (actor, action, application_id, details) VALUES (%s, %s, %s, %s)",
        (actor, action, application_id, Jsonb(details or {})),
    )
