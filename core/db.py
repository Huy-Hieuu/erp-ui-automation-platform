from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from core.config import get_settings

type Conn = AsyncConnection[DictRow]
type Pool = AsyncConnectionPool[Conn]


def create_pool(dsn: str | None = None, *, min_size: int = 1, max_size: int = 10) -> Pool:
    """Pool of autocommit connections returning dict rows. Open it with `await pool.open()`."""
    return AsyncConnectionPool(
        dsn or get_settings().database_url,
        connection_class=AsyncConnection[DictRow],
        min_size=min_size,
        max_size=max_size,
        kwargs={"autocommit": True, "row_factory": dict_row},
        open=False,
    )


async def connect(dsn: str | None = None) -> Conn:
    return await AsyncConnection.connect(
        dsn or get_settings().database_url, autocommit=True, row_factory=dict_row
    )
