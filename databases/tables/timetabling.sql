CREATE TABLE lecturers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
) STRICT;

CREATE TABLE cohorts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
) STRICT;

CREATE TABLE equipment (
    name TEXT PRIMARY KEY CHECK (name = lower(trim(name)) AND name <> '')
) STRICT;

CREATE TABLE rooms (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    operational INTEGER NOT NULL DEFAULT 1 CHECK (operational IN (0, 1)),
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
) STRICT;

CREATE TABLE courses (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    lecturer_id TEXT NOT NULL REFERENCES lecturers (id),
    cohort_id TEXT NOT NULL REFERENCES cohorts (id),
    enrolment INTEGER NOT NULL CHECK (enrolment > 0),
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
) STRICT;

CREATE TABLE course_equipment (
    course_id TEXT NOT NULL REFERENCES courses (id),
    equipment_name TEXT NOT NULL REFERENCES equipment (name),
    PRIMARY KEY (course_id, equipment_name)
) STRICT;

CREATE TABLE room_equipment (
    room_id TEXT NOT NULL REFERENCES rooms (id),
    equipment_name TEXT NOT NULL REFERENCES equipment (name),
    PRIMARY KEY (room_id, equipment_name)
) STRICT;

CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL UNIQUE REFERENCES courses (id),
    duration_minutes INTEGER NOT NULL DEFAULT 60 CHECK (duration_minutes = 60),
    state TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (state IN ('PENDING', 'CONFIRMED', 'UNRESOLVED'))
) STRICT;

CREATE TABLE slots (
    id TEXT PRIMARY KEY,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 5),
    start_minute INTEGER NOT NULL CHECK (start_minute IN (540, 600, 660, 840)),
    end_minute INTEGER NOT NULL CHECK (end_minute = start_minute + 60),
    UNIQUE (weekday, start_minute)
) STRICT;

CREATE TABLE lecturer_availability (
    lecturer_id TEXT NOT NULL REFERENCES lecturers (id),
    slot_id TEXT NOT NULL REFERENCES slots (id),
    allowed INTEGER NOT NULL CHECK (allowed IN (0, 1)),
    preference INTEGER NOT NULL DEFAULT 1 CHECK (preference BETWEEN 0 AND 2),
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0),
    PRIMARY KEY (lecturer_id, slot_id)
) STRICT;

CREATE TABLE course_preferences (
    course_id TEXT NOT NULL REFERENCES courses (id),
    slot_id TEXT NOT NULL REFERENCES slots (id),
    preference INTEGER NOT NULL CHECK (preference BETWEEN 0 AND 2),
    PRIMARY KEY (course_id, slot_id)
) STRICT;

CREATE TABLE room_unavailability (
    room_id TEXT NOT NULL REFERENCES rooms (id),
    slot_id TEXT NOT NULL REFERENCES slots (id),
    PRIMARY KEY (room_id, slot_id)
) STRICT;

CREATE TABLE scheduling_epochs (
    id INTEGER PRIMARY KEY CHECK (id > 0),
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE scheduling_transactions (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id),
    epoch_id INTEGER NOT NULL REFERENCES scheduling_epochs (id),
    round INTEGER NOT NULL CHECK (round BETWEEN 1 AND 3),
    candidate TEXT NOT NULL CHECK (json_valid(candidate) AND json_type(candidate) = 'object'),
    UNIQUE (id, session_id, epoch_id)
) STRICT;

CREATE TABLE resource_holds (
    id TEXT PRIMARY KEY,
    transaction_id TEXT NOT NULL REFERENCES scheduling_transactions (id),
    lecturer_id TEXT REFERENCES lecturers (id),
    room_id TEXT REFERENCES rooms (id),
    slot_id TEXT NOT NULL REFERENCES slots (id),
    state TEXT NOT NULL CHECK (state IN ('HELD', 'PREPARED', 'COMMITTED', 'RELEASED')),
    expires_at TEXT,
    version INTEGER NOT NULL CHECK (version >= 0),
    CHECK ((lecturer_id IS NULL) <> (room_id IS NULL)),
    CHECK (state <> 'HELD' OR expires_at IS NOT NULL)
) STRICT;

CREATE UNIQUE INDEX active_lecturer_hold ON resource_holds (lecturer_id, slot_id)
    WHERE lecturer_id IS NOT NULL AND state IN ('HELD', 'PREPARED', 'COMMITTED');

CREATE UNIQUE INDEX active_room_hold ON resource_holds (room_id, slot_id)
    WHERE room_id IS NOT NULL AND state IN ('HELD', 'PREPARED', 'COMMITTED');

CREATE TABLE group_reservations (
    transaction_id TEXT PRIMARY KEY REFERENCES scheduling_transactions (id),
    cohort_id TEXT NOT NULL REFERENCES cohorts (id),
    slot_id TEXT NOT NULL REFERENCES slots (id),
    state TEXT NOT NULL CHECK (state IN ('HELD', 'PREPARED', 'COMMITTED', 'RELEASED'))
) STRICT;

CREATE UNIQUE INDEX active_group_reservation ON group_reservations (cohort_id, slot_id)
    WHERE state IN ('HELD', 'PREPARED', 'COMMITTED');

CREATE TABLE decisions (
    id TEXT PRIMARY KEY,
    transaction_id TEXT NOT NULL UNIQUE REFERENCES scheduling_transactions (id),
    outcome TEXT NOT NULL CHECK (outcome IN ('COMMIT', 'ABORT')),
    reason TEXT,
    decided_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (id, transaction_id, outcome)
) STRICT;

CREATE TABLE decision_receipts (
    decision_id TEXT NOT NULL REFERENCES decisions (id),
    participant TEXT NOT NULL CHECK (participant IN ('A2', 'A3')),
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (decision_id, participant)
) STRICT;

CREATE TABLE publications (
    version INTEGER PRIMARY KEY CHECK (version > 0),
    epoch_id INTEGER NOT NULL REFERENCES scheduling_epochs (id),
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE assignments (
    id TEXT PRIMARY KEY,
    transaction_id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL,
    epoch_id INTEGER NOT NULL,
    lecturer_id TEXT NOT NULL REFERENCES lecturers (id),
    cohort_id TEXT NOT NULL REFERENCES cohorts (id),
    room_id TEXT NOT NULL REFERENCES rooms (id),
    slot_id TEXT NOT NULL REFERENCES slots (id),
    decision_id TEXT NOT NULL UNIQUE,
    decision_outcome TEXT GENERATED ALWAYS AS ('COMMIT') VIRTUAL,
    state TEXT NOT NULL DEFAULT 'COMMITTED'
        CHECK (state IN ('COMMITTED', 'PUBLISHED', 'INVALIDATED')),
    publication_version INTEGER REFERENCES publications (version),
    CHECK (state <> 'PUBLISHED' OR publication_version IS NOT NULL),
    FOREIGN KEY (transaction_id, session_id, epoch_id)
        REFERENCES scheduling_transactions (id, session_id, epoch_id),
    FOREIGN KEY (decision_id, transaction_id, decision_outcome)
        REFERENCES decisions (id, transaction_id, outcome)
) STRICT;

CREATE UNIQUE INDEX current_session_assignment ON assignments (session_id)
    WHERE state IN ('COMMITTED', 'PUBLISHED');

CREATE INDEX published_cohort_timetable ON assignments (cohort_id, slot_id)
    WHERE state = 'PUBLISHED';

CREATE TABLE unresolved_requests (
    epoch_id INTEGER NOT NULL REFERENCES scheduling_epochs (id),
    session_id TEXT NOT NULL REFERENCES sessions (id),
    attempt_count INTEGER NOT NULL CHECK (attempt_count BETWEEN 0 AND 3),
    reasons TEXT NOT NULL CHECK (json_valid(reasons) AND json_type(reasons) = 'array'),
    suggested_correction TEXT,
    PRIMARY KEY (epoch_id, session_id)
) STRICT;

CREATE TABLE audit_events (
    id TEXT PRIMARY KEY,
    transaction_id TEXT REFERENCES scheduling_transactions (id),
    actor TEXT NOT NULL,
    event TEXT NOT NULL,
    reason TEXT,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TRIGGER audit_events_no_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'Audit events are append-only');
END;

CREATE TRIGGER audit_events_no_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'Audit events are append-only');
END;

CREATE TABLE outbox (
    message_id TEXT PRIMARY KEY,
    destination TEXT NOT NULL,
    body TEXT NOT NULL CHECK (json_valid(body) AND json_type(body) = 'object'),
    delivered INTEGER NOT NULL DEFAULT 0 CHECK (delivered IN (0, 1))
) STRICT;

CREATE TABLE inbox (
    message_id TEXT PRIMARY KEY,
    response TEXT CHECK (response IS NULL OR json_valid(response))
) STRICT;
