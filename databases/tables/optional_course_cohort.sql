CREATE TABLE courses_with_optional_cohort (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    lecturer_id TEXT REFERENCES lecturers (id),
    cohort_id TEXT REFERENCES cohorts (id),
    enrolment INTEGER NOT NULL CHECK (enrolment > 0),
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
) STRICT;

INSERT INTO courses_with_optional_cohort (id, name, lecturer_id, cohort_id, enrolment, version)
SELECT id, name, lecturer_id, cohort_id, enrolment, version FROM courses;
DROP TABLE courses;
ALTER TABLE courses_with_optional_cohort RENAME TO courses;
