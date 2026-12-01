-- Athlete profile + coach memories (2026-09-03 M16 spec). The profile is the
-- coach's durable "who is this user" layer, injected into every advice
-- prompt beside the per-turn data snapshot. Three parts, three writers:
-- ai_text (generation, or the user editing it), user_notes (the user only),
-- coach_memories (the coach's `remember` tool, or the user deleting). A
-- regeneration replaces ai_text and nothing else.
CREATE TABLE athlete_profile (
    user_id         INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    ai_text         TEXT,            -- AI-written Markdown; the user may edit it
    ai_generated_at TEXT,            -- when the AI last wrote ai_text
    ai_model        TEXT,            -- "provider/model" that wrote it (audit)
    user_notes      TEXT,            -- user-written; the AI never touches it
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE coach_memories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_coach_memories_user ON coach_memories(user_id, id);
