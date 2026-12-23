-- Per-activity time series and route (heart rate, speed, elevation, position),
-- one compact JSON document per activity: always read and written whole, and
-- already downsampled by Garmin, so a row per sample would buy nothing.
-- A row whose track_json is '{}' means "fetched, Garmin had no samples"
-- (a manual entry); no row means "not fetched yet". That is the whole gate,
-- separate from activities.detail_synced_at so history synced before this
-- migration is filled in gradually.
CREATE TABLE activity_track (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity_id TEXT NOT NULL,
    track_json  TEXT NOT NULL,
    synced_at   TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, activity_id)
);
