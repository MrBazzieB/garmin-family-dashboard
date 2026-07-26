import logging
from typing import Any

from garmin_dashboard.db import ConnectionLike

logger = logging.getLogger(__name__)


def sync_snapshot(conn: ConnectionLike, user_id: int, client: Any, today: str) -> None:
    """Current-value-only endpoints. Filled in by the performance tier task."""
    return


def sync_ranges(
    conn: ConnectionLike, user_id: int, client: Any, days: list[str]
) -> None:
    """Endpoints where one call covers the whole window. Filled in later."""
    return
