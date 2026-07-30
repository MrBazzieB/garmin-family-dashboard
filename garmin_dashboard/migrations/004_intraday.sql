-- Intraday time series (milestone 10). Retention is a rolling window
-- (intraday_retention_days, default 7): points AND ledger rows older than the
-- cutoff are pruned after each sync. Daily aggregates come from Garmin's own
-- daily endpoints, so nothing durable is lost when a day ages out.

-- One row per series per day: the retention ledger. Within the window, a row
-- with point_count 0 means "fetched, Garmin had nothing" (real state for SpO2
-- on a watch without pulse-ox scheduling); no row means "not synced yet".
-- raw_json keeps the source payload per the project convention — except for
-- body_battery, whose points arrive inside the stress payload, so its
-- raw_json is NULL and the payload lives on the stress row for the same day.
CREATE TABLE intraday_day (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date        TEXT NOT NULL,
    series      TEXT NOT NULL,
    point_count INTEGER NOT NULL DEFAULT 0,
    raw_json    TEXT,
    synced_at   TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, date, series)
);

-- offset_seconds is from LOCAL midnight (Garmin's startTimestampGMT anchor),
-- never a UTC clock time — an integer offset cannot be shifted by a timezone.
-- value is NULL for off-wrist gaps (Garmin encodes them as -1/-2), so charts
-- show gaps rather than fake readings. No per-point raw_json by design.
CREATE TABLE intraday_point (
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date           TEXT NOT NULL,
    series         TEXT NOT NULL,
    offset_seconds INTEGER NOT NULL,
    value          REAL,
    PRIMARY KEY (user_id, date, series, offset_seconds)
);

CREATE INDEX idx_intraday_point_user_date_series
    ON intraday_point(user_id, date, series);
