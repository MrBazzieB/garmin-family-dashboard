-- Saved dashboards (milestone 13). A dashboard is an ordered list of chart
-- specs; the list is small (<= 24), strictly ordered, and always read and
-- written whole, so it lives in one JSON column instead of a child table.
-- charts_json is validated by Pydantic on every write (api/dashboards.py);
-- array order IS display order. DELETE hard-deletes: a dashboard is layout,
-- not history (unlike goals, which archive).
CREATE TABLE dashboards (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    charts_json TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX idx_dashboards_user ON dashboards(user_id);
