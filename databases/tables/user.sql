CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE
        CHECK (email = trim(email) AND email <> ''),
    password_hash TEXT NOT NULL CHECK (password_hash <> ''),
    role TEXT NOT NULL CHECK (role IN ('ADMINISTRATOR', 'LECTURER')),
    lecturer_id TEXT UNIQUE REFERENCES lecturers (id),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at INTEGER NOT NULL DEFAULT (unixepoch()),
    CHECK (
        (role = 'ADMINISTRATOR' AND lecturer_id IS NULL)
        OR (role = 'LECTURER' AND lecturer_id IS NOT NULL)
    )
) STRICT;

CREATE TABLE login_sessions (
    -- Store a SHA-256 digest of the random session token.
    token_hash BLOB PRIMARY KEY CHECK (length(token_hash) = 32),
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL DEFAULT (unixepoch()),
    expires_at INTEGER NOT NULL CHECK (expires_at > created_at)
) STRICT;

CREATE INDEX login_sessions_by_user ON login_sessions (user_id);
