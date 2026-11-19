"""Helpers every sync tier shares. A leaf module: it imports nothing from the
sync package, so the tiers can import it at top level."""

import logging
from collections.abc import Callable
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


def guarded[**P, R](
    endpoint: Callable[P, R], *args: P.args, **kwargs: P.kwargs
) -> R | None:
    """Call one Garmin endpoint, absorbing its failure.

    Per-endpoint isolation: HRV returning a 500 must not cost that day its
    steps or sleep. Returns None on failure so callers can skip the write.
    Only the call is guarded: the caller binds the method (client.get_hrv_data),
    so a source missing an endpoint raises AttributeError at the call site
    instead of quietly syncing None forever.
    """
    try:
        return endpoint(*args, **kwargs)
    except Exception as exc:
        name = getattr(endpoint, "__name__", repr(endpoint))
        logger.warning("endpoint %s failed: %s", name, exc, exc_info=True)
        return None
