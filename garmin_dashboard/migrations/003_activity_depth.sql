-- Per-activity depth, fetched once per activity (activities are immutable
-- after upload; activities.detail_synced_at from migration 002 is the gate).

-- One row per lap/split, from get_activity_splits' lapDTOs. Pace is derived
-- from avg_speed_mps in the frontend, not stored.
CREATE TABLE activity_split (
    user_id                  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity_id              TEXT NOT NULL,
    split_index              INTEGER NOT NULL,
    distance_m               REAL,
    duration_seconds         REAL,
    moving_duration_seconds  REAL,
    elevation_gain_m         REAL,
    elevation_loss_m         REAL,
    avg_speed_mps            REAL,
    max_speed_mps            REAL,
    avg_hr                   INTEGER,
    max_hr                   INTEGER,
    avg_power                REAL,
    calories                 REAL,
    synced_at                TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, activity_id, split_index)
);

-- Time-in-zone distributions. kind is 'hr' or 'power'; power zones are
-- sport-dependent and simply absent for most activities.
CREATE TABLE activity_zone (
    user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity_id        TEXT NOT NULL,
    kind               TEXT NOT NULL,
    zone_number        INTEGER NOT NULL,
    secs_in_zone       REAL,
    zone_low_boundary  INTEGER,
    synced_at          TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, activity_id, kind, zone_number)
);

-- One row per activity: weather at start, assigned gear, strength sets.
-- weather_temp_f is Garmin's native Fahrenheit; the frontend converts.
-- All-null weather (indoor activities) writes no weather columns.
CREATE TABLE activity_detail (
    user_id                 INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity_id             TEXT NOT NULL,
    weather_temp_f          INTEGER,
    weather_apparent_temp_f INTEGER,
    weather_humidity_pct    INTEGER,
    weather_wind_mph        INTEGER,
    weather_desc            TEXT,
    gear_json               TEXT,
    exercise_sets_json      TEXT,
    raw_json                TEXT,
    synced_at               TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, activity_id)
);

CREATE INDEX idx_activity_split_user_activity
    ON activity_split(user_id, activity_id);
CREATE INDEX idx_activity_zone_user_activity
    ON activity_zone(user_id, activity_id);
