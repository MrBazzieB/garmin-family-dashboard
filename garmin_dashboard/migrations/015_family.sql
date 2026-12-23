-- Family sharing: the one deliberate exception to "each user sees only their
-- own data", and it is opt-in twice over. Joining a family shows your name to
-- its members and nothing else; each category of data is then shared by its
-- own row in family_sharing. No row, no sharing. family.py is the only module
-- that reads another user's rows, and it reads them through these tables.
--
-- A family is the set of members carrying the same family_id (a random token):
-- there is no families table because a family has no attributes of its own, and
-- every table here belongs to a user and dies with them.
CREATE TABLE family_members (
    user_id   INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    family_id TEXT NOT NULL,
    joined_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))
);
CREATE INDEX idx_family_members_family ON family_members(family_id);

CREATE TABLE family_sharing (
    user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL
             CHECK (category IN ('movement', 'workouts', 'sleep', 'recovery')),
    PRIMARY KEY (user_id, category)
);

-- Single-use links. With a family_id the link joins that family (creating an
-- account first if need be); without one it only lets its holder create an
-- account, sharing nothing with anyone. Only the hash is stored, so a copy of
-- the database cannot be used to get in. expires_at is epoch seconds from
-- auth.now().
CREATE TABLE family_invites (
    code_hash  TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    family_id  TEXT,
    expires_at INTEGER NOT NULL
);

CREATE TABLE family_challenges (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    family_id  TEXT NOT NULL,
    name       TEXT NOT NULL,
    metric     TEXT NOT NULL,
    mode       TEXT NOT NULL CHECK (mode IN ('race', 'together')),
    target     REAL,
    start_date TEXT NOT NULL,
    end_date   TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_family_challenges_family ON family_challenges(family_id, end_date);

-- Joining a challenge shares that one metric's total for the challenge's own
-- dates, whatever family_sharing says.
CREATE TABLE family_challenge_members (
    challenge_id INTEGER NOT NULL REFERENCES family_challenges(id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (challenge_id, user_id)
);

CREATE TABLE family_cheers (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    owner_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity_id TEXT NOT NULL,
    PRIMARY KEY (user_id, owner_id, activity_id),
    FOREIGN KEY (owner_id, activity_id)
        REFERENCES activities(user_id, activity_id) ON DELETE CASCADE
);
CREATE INDEX idx_family_cheers_activity ON family_cheers(owner_id, activity_id);
