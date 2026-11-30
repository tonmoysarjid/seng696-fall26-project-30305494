CREATE TEMP TABLE saved_cohort_semesters AS SELECT id, semester_number FROM cohorts;

ALTER TABLE cohorts DROP COLUMN study_year;
ALTER TABLE cohorts DROP COLUMN semester_number;
ALTER TABLE cohorts ADD COLUMN semester_number INTEGER CHECK (semester_number BETWEEN 1 AND 12);
ALTER TABLE cohorts ADD COLUMN study_year INTEGER
    GENERATED ALWAYS AS ((semester_number - 1) / 2 + 1) VIRTUAL;

UPDATE cohorts
SET semester_number = (SELECT semester_number FROM saved_cohort_semesters WHERE id = cohorts.id);
DROP TABLE saved_cohort_semesters;
