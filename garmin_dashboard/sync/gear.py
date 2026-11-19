"""Gear, mirrored read-only from Garmin. Never creates or edits gear there."""

import json
from typing import Any

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import guarded, upsert
from garmin_dashboard.sync.source import GarminSource, Payload


def gear_name(item: dict[str, Any]) -> str | None:
    """displayName is "" on real payloads; customMakeModel carries the name
    the user actually typed, so prefer it and fall back to make/model."""
    name = (
        (item.get("customMakeModel") or "").strip()
        or (item.get("displayName") or "").strip()
        or " ".join(
            p for p in (item.get("gearMakeName"), item.get("gearModelName")) if p
        )
    )
    return name or None


def parse_gear(item: Payload, stats: Payload) -> dict[str, Any] | None:
    """One gear row. None for an item without a uuid, which can't be keyed."""
    if not isinstance(item, dict) or not item.get("uuid"):
        return None
    if not isinstance(stats, dict):
        stats = {}
    row: dict[str, Any] = {
        "gear_uuid": item["uuid"],
        "display_name": gear_name(item),
        "make": item.get("gearMakeName"),
        "model": item.get("gearModelName"),
        "gear_type": item.get("gearTypeName"),
        "status": item.get("gearStatusName"),
        "date_begin": (item.get("dateBegin") or "")[:10] or None,
        "date_end": (item.get("dateEnd") or "")[:10] or None,
        "maximum_meters": item.get("maximumMeters"),
        "raw_json": json.dumps({"gear": item, "stats": stats}),
    }
    # Only include stats columns when the endpoint succeeded; a transient
    # 500 from get_gear_stats must not null-out last sync's good values.
    if stats.get("totalDistance") is not None:
        row["total_distance"] = stats["totalDistance"]
    if stats.get("totalActivities") is not None:
        row["total_activities"] = stats["totalActivities"]
    return row


def sync_gear(conn: ConnectionLike, user_id: int, client: GarminSource) -> None:
    profile = guarded(client.get_user_profile)
    profile_id = profile.get("id") if isinstance(profile, dict) else None
    if not profile_id:
        return
    items = guarded(client.get_gear, str(profile_id))
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not item.get("uuid"):
            continue
        row = parse_gear(item, guarded(client.get_gear_stats, item["uuid"]))
        if row is not None:
            upsert(conn, "gear", ["user_id", "gear_uuid"], {"user_id": user_id} | row)
