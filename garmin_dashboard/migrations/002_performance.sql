-- Garmin's own computed performance and readiness metrics.
-- One row per user per calendar day. Every column is nullable: Garmin computes
-- these only when it has the inputs, and a day with no VO2 max reading is a
-- normal state, not an error.
CREATE TABLE performance_daily (
    user_id                     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date                        TEXT NOT NULL,
    readiness_score             INTEGER,
    readiness_level             TEXT,
    readiness_feedback          TEXT,
    readiness_sleep_score       INTEGER,
    readiness_recovery_time     INTEGER,
    readiness_acute_load        INTEGER,
    -- Precise value (44.4), never the rounded vo2MaxValue (44.0): rounding to
    -- integers hides most real movement in a metric that changes by tenths.
    -- Written only on dates Garmin actually recomputed it — no carry-forward.
    vo2_max                     REAL,
    hrv_last_night_avg          INTEGER,
    hrv_weekly_avg              INTEGER,
    hrv_last_night_5min_high    INTEGER,
    hrv_status                  TEXT,
    endurance_score             INTEGER,
    hill_score                  INTEGER,
    hill_strength_score         INTEGER,
    hill_endurance_score        INTEGER,
    moderate_intensity_minutes  INTEGER,
    vigorous_intensity_minutes  INTEGER,
    intensity_minutes_goal      INTEGER,
    fitness_age                 REAL,
    chronological_age           INTEGER,
    running_tolerance           INTEGER,
    raw_json                    TEXT,
    synced_at                   TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, date)
);

-- Current-value-only metrics that have no per-day history. `kind` keeps
-- race predictions, FTP and latest VO2 max in separate rows for the same day.
CREATE TABLE performance_snapshot (
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date         TEXT NOT NULL,
    kind         TEXT NOT NULL,
    -- measured_on is the date Garmin took the reading, which is often older
    -- than `date` (the sync date). The VO2 tile shows "44.5 · measured 25 Jul"
    -- rather than implying it is today's number.
    measured_on  TEXT,
    value        REAL,
    value_text   TEXT,
    raw_json     TEXT,
    synced_at    TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, date, kind)
);

-- Read-only mirror of Garmin gear. This dashboard never creates or edits gear.
CREATE TABLE gear (
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    gear_uuid        TEXT NOT NULL,
    display_name     TEXT,
    make             TEXT,
    model            TEXT,
    gear_type        TEXT,
    status           TEXT,
    date_begin       TEXT,
    date_end         TEXT,
    maximum_meters   REAL,
    total_distance   REAL,
    total_activities INTEGER,
    raw_json         TEXT,
    synced_at        TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, gear_uuid)
);

-- Per-user preferences. Created here; first used by the AI Coach in M12.
CREATE TABLE user_settings (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    raw_json   TEXT,
    synced_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Gates the per-activity detail calls added in M9: activities are immutable
-- once uploaded, so detail is fetched once and never again.
ALTER TABLE activities ADD COLUMN detail_synced_at TEXT;

CREATE INDEX idx_performance_daily_user_date ON performance_daily(user_id, date);
CREATE INDEX idx_performance_snapshot_user_kind
    ON performance_snapshot(user_id, kind, date);
CREATE INDEX idx_gear_user ON gear(user_id);
