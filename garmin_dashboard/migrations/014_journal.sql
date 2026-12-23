-- Daily journal: what the watch cannot know. A day is a mood, a note, and any
-- number of tags; the tags are what journal.impact() compares the following
-- night against. Never written to Garmin, never shared with the family.
CREATE TABLE journal_days (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date       TEXT NOT NULL,
    mood       INTEGER CHECK (mood BETWEEN 1 AND 5),
    note       TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, date)
);

CREATE TABLE journal_tags (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date    TEXT NOT NULL,
    tag     TEXT NOT NULL,
    PRIMARY KEY (user_id, date, tag)
);
CREATE INDEX idx_journal_tags_user_tag ON journal_tags(user_id, tag);
