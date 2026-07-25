CREATE TABLE users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    display_name    TEXT,
    garmin_linked   INTEGER NOT NULL DEFAULT 0,
    garmin_status   TEXT,
    last_sync_at    TEXT,
    last_sync_error TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE daily_summary (
    user_id              INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date                 TEXT NOT NULL,
    steps                INTEGER,
    step_goal            INTEGER,
    distance_m           REAL,
    calories             INTEGER,
    active_minutes       INTEGER,
    floors_climbed       INTEGER,
    resting_hr           INTEGER,
    min_hr               INTEGER,
    max_hr               INTEGER,
    avg_stress           INTEGER,
    body_battery_high    INTEGER,
    body_battery_low     INTEGER,
    body_battery_current INTEGER,
    raw_json             TEXT,
    synced_at            TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, date)
);

CREATE TABLE sleep (
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date             TEXT NOT NULL,
    total_seconds    INTEGER,
    deep_seconds     INTEGER,
    light_seconds    INTEGER,
    rem_seconds      INTEGER,
    awake_seconds    INTEGER,
    sleep_score      INTEGER,
    resting_hr       INTEGER,
    avg_respiration  REAL,
    raw_json         TEXT,
    synced_at        TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, date)
);

CREATE TABLE activities (
    user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity_id        TEXT NOT NULL,
    date               TEXT NOT NULL,
    start_time_local   TEXT,
    activity_type      TEXT,
    name               TEXT,
    duration_seconds   REAL,
    distance_m         REAL,
    calories           INTEGER,
    avg_hr             INTEGER,
    max_hr             INTEGER,
    avg_speed_mps      REAL,
    elevation_gain_m   REAL,
    training_load      REAL,
    raw_json           TEXT,
    synced_at          TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, activity_id)
);

CREATE TABLE body_comp (
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date          TEXT NOT NULL,
    weight_g      REAL,
    bmi           REAL,
    body_fat_pct  REAL,
    body_water_pct REAL,
    muscle_mass_g REAL,
    bone_mass_g   REAL,
    raw_json      TEXT,
    synced_at     TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, date)
);

CREATE INDEX idx_daily_summary_user_date ON daily_summary(user_id, date);
CREATE INDEX idx_sleep_user_date ON sleep(user_id, date);
CREATE INDEX idx_activities_user_date ON activities(user_id, date);
CREATE INDEX idx_body_comp_user_date ON body_comp(user_id, date);
