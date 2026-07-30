-- App-native goals (milestone 11). Garmin's goal feature is empty on both
-- live accounts and limited to steps/distance/activity counts, so goals are
-- built here instead: any metric in the chart_spec catalogue is a valid
-- target. Never written to Garmin.
--
-- source/state exist from day one for the M12 coach: a user-created goal is
-- ('user', 'active'); the coach may only insert ('coach', 'proposed') and only
-- the user's Accept (a normal authenticated PATCH) activates it.
-- DELETE archives (sets archived_at) so a completed goal's history survives.
CREATE TABLE goals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    metric      TEXT NOT NULL,
    target      REAL NOT NULL,
    comparison  TEXT NOT NULL CHECK (comparison IN ('at_least', 'at_most')),
    period      TEXT NOT NULL CHECK (period IN ('day', 'week', 'month', 'custom')),
    start_date  TEXT,
    end_date    TEXT,
    source      TEXT NOT NULL DEFAULT 'user' CHECK (source IN ('user', 'coach')),
    state       TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('proposed', 'active')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    archived_at TEXT
);

CREATE INDEX idx_goals_user ON goals(user_id, archived_at);
