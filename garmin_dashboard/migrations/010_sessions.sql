-- Server-side sessions: the signed cookie names a row here, so logging out
-- (deleting the row) revokes every token for that session, including one
-- re-issued by a /me that was in flight during the logout. Times are epoch
-- seconds from auth.now(), the clock the cookie signature also uses.
CREATE TABLE sessions (
    id           TEXT PRIMARY KEY,   -- secrets.token_urlsafe(32)
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   INTEGER NOT NULL,
    last_seen_at INTEGER NOT NULL
);

CREATE INDEX idx_sessions_user ON sessions(user_id);
CREATE INDEX idx_sessions_last_seen ON sessions(last_seen_at);
