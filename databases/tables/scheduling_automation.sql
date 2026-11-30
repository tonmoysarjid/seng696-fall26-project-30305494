CREATE TABLE automation_cohorts (
    cohort_id TEXT PRIMARY KEY REFERENCES cohorts (id) ON DELETE CASCADE
) STRICT;

ALTER TABLE scheduling_epochs ADD COLUMN source TEXT NOT NULL DEFAULT 'Scheduling run';
ALTER TABLE scheduling_epochs ADD COLUMN completed INTEGER NOT NULL DEFAULT 1 CHECK (completed IN (0, 1));
