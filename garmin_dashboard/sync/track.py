"""Per-activity time series and route, from Garmin's activity details endpoint.

One call per activity, once ever: activities are immutable after upload.
Garmin downsamples to MAX_SAMPLES, which is what a chart and a route outline
can show, so nothing is stored that the page would throw away.
"""

import json
import logging
from typing import Any

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import as_dict, as_list, guarded, upsert
from garmin_dashboard.sync.progress import Progress
from garmin_dashboard.sync.source import GarminSource, Payload

logger = logging.getLogger(__name__)

MAX_SAMPLES = 400

# Tracks fetched per sync. New activities always fit; the rest of the budget
# works backwards through history, so an existing install catches up over a few
# days instead of making hundreds of extra calls in one go.
MAX_PER_SYNC = 100

# Our channel -> Garmin's metric keys, first present wins, and the decimals
# worth keeping.
_CHANNELS: dict[str, tuple[tuple[str, ...], int]] = {
    "distance_m": (("sumDistance",), 0),
    "heart_rate": (("directHeartRate",), 0),
    "speed_mps": (("directSpeed",), 2),
    "elevation_m": (("directElevation",), 1),
    "cadence": (("directDoubleCadence", "directBikeCadence"), 0),
    "power": (("directPower",), 0),
    "lat": (("directLatitude",), 5),
    "lon": (("directLongitude",), 5),
}


def sync_tracks(
    conn: ConnectionLike,
    user_id: int,
    client: GarminSource,
    tracker: Progress | None = None,
) -> int:
    rows = conn.execute(
        "SELECT a.activity_id FROM activities a LEFT JOIN activity_track t"
        " ON t.user_id = a.user_id AND t.activity_id = a.activity_id"
        " WHERE a.user_id = ? AND t.activity_id IS NULL"
        " ORDER BY a.date DESC, a.activity_id DESC LIMIT ?",
        (user_id, MAX_PER_SYNC),
    ).fetchall()
    tracker = tracker or Progress()
    tracker.begin("tracks", len(rows))
    stored = 0
    for row in rows:
        tracker.step()
        activity_id = row["activity_id"]
        payload = guarded(
            client.get_activity_details, activity_id, MAX_SAMPLES, MAX_SAMPLES
        )
        # A failed call leaves no row, so the next sync retries it.
        if not isinstance(payload, dict):
            continue
        upsert(
            conn,
            "activity_track",
            ["user_id", "activity_id"],
            {
                "user_id": user_id,
                "activity_id": activity_id,
                "track_json": json.dumps(parse_track(payload), separators=(",", ":")),
            },
        )
        stored += 1
    return stored


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def parse_track(details: Payload) -> dict[str, list[float | None]]:
    """Equal-length columns, {} when there are no timed samples.

    Samples are positional: metricDescriptors says which index holds which
    metric, and the order differs by device and sport. Channels with no value
    at all are left out, so the page can tell "no power meter" from a gap.
    """
    details = as_dict(details)
    index = {
        d["key"]: d["metricsIndex"]
        for d in as_list(details.get("metricDescriptors"))
        if isinstance(d, dict)
        and isinstance(d.get("key"), str)
        and isinstance(d.get("metricsIndex"), int)
        and d["metricsIndex"] >= 0
    }
    if "directTimestamp" not in index:
        return {}

    def value(metrics: list[Any], key: str) -> float | None:
        at = index.get(key)
        return None if at is None or at >= len(metrics) else _number(metrics[at])

    samples = []
    for sample in as_list(details.get("activityDetailMetrics")):
        metrics = as_list(as_dict(sample).get("metrics"))
        at_ms = value(metrics, "directTimestamp")
        if at_ms is not None:
            samples.append((at_ms, metrics))
    if not samples:
        return {}
    samples.sort(key=lambda s: s[0])
    start = samples[0][0]
    track: dict[str, list[float | None]] = {
        "seconds": [round((at_ms - start) / 1000) for at_ms, _ in samples]
    }
    for channel, (keys, digits) in _CHANNELS.items():
        key = next((k for k in keys if k in index), keys[0])
        column = [
            None if (v := value(metrics, key)) is None else round(v, digits or None)
            for _, metrics in samples
        ]
        if any(v is not None for v in column):
            track[channel] = column
    return track
