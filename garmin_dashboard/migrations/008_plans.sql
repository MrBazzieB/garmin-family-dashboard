-- Training plans (milestone 15). A plan is linked to exactly one goal and
-- carries week-by-week measurable targets, auto-tracked against synced data.
-- Progress is computed at read time via chart_spec.execute() — never stored.
--
-- States: 'proposed' (chat-negotiated, inert — the goals precedent) →
-- 'active' (user Accept, which also activates the linked proposed goal in the
-- same transaction) → 'completed' | 'abandoned'. History stays queryable:
-- active plans are never deleted, only abandoned. DELETE applies to proposed
-- plans only and works by deleting the proposed goal — this FK cascades.
--
-- plan_targets.user_id is denormalized (derivable via plan_id) but the
-- privacy invariant applies to every table: every query filters on it, and
-- test_every_data_table_has_user_id_foreign_key requires the FK + CASCADE.
CREATE TABLE plans (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    goal_id     INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    rationale   TEXT,
    start_date  TEXT NOT NULL,       -- a Monday (weeks align to chart_spec's Mon–Sun)
    end_date    TEXT NOT NULL,       -- start + weeks*7 - 1 (derived, stored for queries)
    state       TEXT NOT NULL DEFAULT 'proposed'
                CHECK (state IN ('proposed', 'active', 'completed', 'abandoned')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE plan_targets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id    INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    week       INTEGER NOT NULL,    -- 1-based index from start_date
    metric     TEXT NOT NULL,       -- chart_spec catalogue name
    comparison TEXT NOT NULL CHECK (comparison IN ('at_least', 'at_most')),
    target     REAL NOT NULL,
    UNIQUE (plan_id, week, metric, comparison)
);

CREATE INDEX idx_plans_user ON plans(user_id);
CREATE INDEX idx_plan_targets_plan ON plan_targets(plan_id, week);
