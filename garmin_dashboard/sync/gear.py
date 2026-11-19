"""Gear, mirrored read-only from Garmin. Never creates or edits gear there."""

import json
from typing import Any

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import as_dict, as_list, guarded, iso_day, upsert
from garmin_dashboard.sync.source import GarminSource, Payload


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _has_uuid(item: Payload) -> bool:
    uuid = as_dict(item).get("uuid")
    return isinstance(uuid, str) and uuid != ""


def gear_name(item: dict[str, Any]) -> str | None:
    """displayName is "" on real payloads; customMakeModel carries the name
    the user actually typed, so prefer it and fall back to make/model."""
    name = (
        _text(item.get("customMakeModel"))
        or _text(item.get("displayName"))
        or " ".join(
            p
            for p in (_text(item.get("gearMakeName")), _text(item.get("gearModelName")))
            if p
        )
    )
    return name or None


def parse_gear(item: Payload, stats: Payload) -> dict[str, Any] | None:
    """One gear row. None for an item without a uuid, which can't be keyed."""
    if not _has_uuid(item):
        return None
    stats = as_dict(stats)
    row: dict[str, Any] = {
        "gear_uuid": item["uuid"],
        "display_name": gear_name(item),
        "make": item.get("gearMakeName"),
        "model": item.get("gearModelName"),
        "gear_type": item.get("gearTypeName"),
        "status": item.get("gearStatusName"),
        "date_begin": iso_day(item.get("dateBegin")),
        "date_end": iso_day(item.get("dateEnd")),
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
    profile_id = as_dict(profile).get("id")
    if not profile_id:
        return
    for item in as_list(guarded(client.get_gear, str(profile_id))):
        if not _has_uuid(item):
            continue
        row = parse_gear(item, guarded(client.get_gear_stats, item["uuid"]))
        if row is not None:
            upsert(conn, "gear", ["user_id", "gear_uuid"], {"user_id": user_id} | row)
