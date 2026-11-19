"""Helpers every sync tier shares. A leaf module: it imports nothing from the
sync package, so the tiers can import it at top level."""

import logging
from typing import Any

from garmin_dashboard.db import ConnectionLike

logger = logging.getLogger(__name__)


def upsert(
    conn: ConnectionLike, table: str, keys: list[str], values: dict[str, Any]
) -> None:
    columns = list(values)
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(f"{c}=excluded.{c}" for c in columns if c not in keys)
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
        f" ON CONFLICT({', '.join(keys)}) DO UPDATE SET {updates},"
        " synced_at=datetime('now')",
        [values[c] for c in columns],
    )


def guarded(client: Any, method: str, *args: Any, **kwargs: Any) -> Any:
    """Run one Garmin endpoint call, absorbing its failure.

    Per-endpoint isolation: HRV returning a 500 must not cost that day its
    steps or sleep. Returns None on failure so callers can skip the write.
    The method is resolved by name inside the try so that a missing attribute
    on a test fake is also absorbed rather than propagating.
    """
    try:
        return getattr(client, method)(*args, **kwargs)
    except Exception as exc:
        logger.warning("endpoint %s failed: %s", method, exc, exc_info=True)
        return None
