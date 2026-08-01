-- Upcoming races mirrored read-only from Garmin's calendar service
-- (2026-08-01 upcoming-races spec). Replace-all per sync: Garmin's current
-- upstream list is the truth (races get added, cancelled, and pass into
-- history there), so there is no synced_at and no soft delete. Past races
-- are deliberately out of scope.
CREATE TABLE race_events (
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_id     INTEGER NOT NULL,
    name         TEXT NOT NULL,
    date         TEXT NOT NULL,      -- YYYY-MM-DD as Garmin sends it
    location     TEXT,
    event_type   TEXT,
    target_value REAL,               -- completionTarget.value
    target_unit  TEXT,               -- completionTarget.unit, e.g. 'kilometer'
    PRIMARY KEY (user_id, event_id)
);
