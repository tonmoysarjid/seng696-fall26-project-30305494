DROP TRIGGER create_lecturer_from_account;
DROP TRIGGER initialize_account_lecturer_slot;

CREATE TABLE configured_slots (
    id TEXT PRIMARY KEY,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 5),
    start_minute INTEGER NOT NULL CHECK (start_minute BETWEEN 0 AND 1380),
    end_minute INTEGER NOT NULL CHECK (end_minute = start_minute + 60),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1))
) STRICT;

INSERT INTO configured_slots (id, weekday, start_minute, end_minute)
SELECT id, weekday, start_minute, end_minute FROM slots;
DROP TABLE slots;
ALTER TABLE configured_slots RENAME TO slots;

CREATE UNIQUE INDEX enabled_slot_start ON slots (weekday, start_minute) WHERE enabled = 1;

CREATE TRIGGER prevent_overlapping_time_slot
BEFORE INSERT ON slots
WHEN NEW.enabled = 1 AND EXISTS (
    SELECT 1 FROM slots s WHERE s.enabled = 1 AND s.weekday = NEW.weekday
        AND s.start_minute < NEW.end_minute AND s.end_minute > NEW.start_minute
)
BEGIN
    SELECT RAISE(ABORT, 'Time slot overlaps an existing slot');
END;

CREATE TRIGGER prevent_overlapping_time_slot_update
BEFORE UPDATE OF weekday, start_minute, end_minute, enabled ON slots
WHEN NEW.enabled = 1 AND EXISTS (
    SELECT 1 FROM slots s WHERE s.id <> OLD.id AND s.enabled = 1 AND s.weekday = NEW.weekday
        AND s.start_minute < NEW.end_minute AND s.end_minute > NEW.start_minute
)
BEGIN
    SELECT RAISE(ABORT, 'Time slot overlaps an existing slot');
END;

CREATE TRIGGER create_lecturer_from_account
AFTER INSERT ON users
WHEN NEW.role = 'LECTURER'
BEGIN
    INSERT INTO lecturers (id, name, user_id)
    VALUES ('user:' || NEW.id, coalesce(NEW.full_name, NEW.email), NEW.id);

    INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
    SELECT 'user:' || NEW.id, id, 1 FROM slots WHERE enabled = 1;
END;

CREATE TRIGGER initialize_lecturer_slot
AFTER INSERT ON slots
WHEN NEW.enabled = 1
BEGIN
    INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
    SELECT id, NEW.id, 1 FROM lecturers;
END;
