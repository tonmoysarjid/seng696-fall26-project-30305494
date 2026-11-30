CREATE TABLE courses_with_lecturer_accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    lecturer_id TEXT REFERENCES lecturers (id),
    cohort_id TEXT NOT NULL REFERENCES cohorts (id),
    enrolment INTEGER NOT NULL CHECK (enrolment > 0),
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
) STRICT;

INSERT INTO courses_with_lecturer_accounts (id, name, lecturer_id, cohort_id, enrolment, version)
SELECT c.id, c.name, CASE WHEN u.role = 'LECTURER' THEN c.lecturer_id END, c.cohort_id, c.enrolment, c.version
FROM courses c LEFT JOIN lecturers l ON l.id = c.lecturer_id
LEFT JOIN users u ON u.id = l.user_id;

DROP TABLE courses;
ALTER TABLE courses_with_lecturer_accounts RENAME TO courses;

-- Keep retired lecturer IDs only where historical assignments or holds still reference them.
DELETE FROM lecturer_availability
WHERE lecturer_id IN (
    SELECT l.id FROM lecturers l WHERE l.user_id IS NULL
      AND NOT EXISTS (SELECT 1 FROM assignments a WHERE a.lecturer_id = l.id)
      AND NOT EXISTS (SELECT 1 FROM resource_holds h WHERE h.lecturer_id = l.id)
);
DELETE FROM lecturers
WHERE user_id IS NULL
  AND NOT EXISTS (SELECT 1 FROM assignments a WHERE a.lecturer_id = lecturers.id)
  AND NOT EXISTS (SELECT 1 FROM resource_holds h WHERE h.lecturer_id = lecturers.id);

DROP TRIGGER initialize_lecturer_slot;
CREATE TRIGGER initialize_lecturer_slot
AFTER INSERT ON slots
WHEN NEW.enabled = 1
BEGIN
    INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
    SELECT id, NEW.id, 1 FROM lecturers WHERE user_id IS NOT NULL;
END;
