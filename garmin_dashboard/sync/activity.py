import json
import logging
from typing import Any

from garmin_dashboard.db import ConnectionLike

logger = logging.getLogger(__name__)


def sync_activities(
    conn: ConnectionLike, user_id: int, client: Any, days: list[str]
) -> int:
    from garmin_dashboard.sync import _upsert

    activities = client.get_activities_by_date(days[0], days[-1]) or []
    for item in activities:
        start = item.get("startTimeLocal") or ""
        _upsert(
            conn,
            "activities",
            ["user_id", "activity_id"],
            {
                "user_id": user_id,
                "activity_id": str(item.get("activityId")),
                "date": start[:10] or days[-1],
                "start_time_local": start or None,
                "activity_type": (item.get("activityType") or {}).get("typeKey"),
                "name": item.get("activityName"),
                "duration_seconds": item.get("duration"),
                "distance_m": item.get("distance"),
                "calories": item.get("calories"),
                "avg_hr": item.get("averageHR"),
                "max_hr": item.get("maxHR"),
                "avg_speed_mps": item.get("averageSpeed"),
                "elevation_gain_m": item.get("elevationGain"),
                "training_load": item.get("activityTrainingLoad"),
                "raw_json": json.dumps(item),
            },
        )
    return len(activities)
