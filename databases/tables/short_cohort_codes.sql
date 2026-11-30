-- Update the parent codes and their references in the same transaction.
PRAGMA defer_foreign_keys = ON;

CREATE TEMP TABLE cohort_code_changes (old_id TEXT PRIMARY KEY, new_id TEXT NOT NULL UNIQUE);

WITH entry_codes AS (
    SELECT id, replace(upper(name), ' ', '-') AS full_code
    FROM cohorts
    WHERE upper(name) GLOB 'FALL [0-9][0-9][0-9][0-9]'
       OR upper(name) GLOB 'WINTER [0-9][0-9][0-9][0-9]'
       OR upper(name) GLOB 'SUMMER [0-9][0-9][0-9][0-9]'
), proposed_codes AS (
    SELECT id, substr(full_code, 1, length(full_code) - 4) || substr(full_code, -2) AS new_id
    FROM entry_codes
    WHERE id IN ('G1', 'G2') OR id = full_code
), distinct_codes AS (
    SELECT id, new_id, count(*) OVER (PARTITION BY new_id) AS matches
    FROM proposed_codes
)
INSERT INTO cohort_code_changes (old_id, new_id)
SELECT id, new_id FROM distinct_codes AS proposed
WHERE matches = 1
  AND NOT EXISTS (SELECT 1 FROM cohorts c WHERE c.id = proposed.new_id COLLATE NOCASE);

UPDATE cohorts SET id = (SELECT new_id FROM cohort_code_changes WHERE old_id = cohorts.id)
WHERE id IN (SELECT old_id FROM cohort_code_changes);

UPDATE courses SET cohort_id = (SELECT new_id FROM cohort_code_changes WHERE old_id = courses.cohort_id)
WHERE cohort_id IN (SELECT old_id FROM cohort_code_changes);

UPDATE assignments SET cohort_id = (SELECT new_id FROM cohort_code_changes WHERE old_id = assignments.cohort_id)
WHERE cohort_id IN (SELECT old_id FROM cohort_code_changes);

UPDATE group_reservations SET cohort_id = (
    SELECT new_id FROM cohort_code_changes WHERE old_id = group_reservations.cohort_id
)
WHERE cohort_id IN (SELECT old_id FROM cohort_code_changes);

UPDATE scheduling_transactions SET candidate = json_set(candidate, '$.cohort_id', (
    SELECT new_id FROM cohort_code_changes WHERE old_id = json_extract(scheduling_transactions.candidate, '$.cohort_id')
))
WHERE json_extract(candidate, '$.cohort_id') IN (SELECT old_id FROM cohort_code_changes);

DROP TABLE cohort_code_changes;
