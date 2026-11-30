CREATE TABLE regular_academic_term (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL CHECK (name IN ('Fall', 'Winter')),
    year INTEGER NOT NULL CHECK (year BETWEEN 2023 AND 9999)
) STRICT;

INSERT INTO regular_academic_term (id, name, year)
SELECT id, CASE name WHEN 'Summer' THEN 'Winter' ELSE name END, year FROM academic_term;

DROP TABLE academic_term;
ALTER TABLE regular_academic_term RENAME TO academic_term;

-- Remove unused generated Summer cohorts while retaining linked records and custom groups.
DELETE FROM cohorts
WHERE upper(name) GLOB 'SUMMER [0-9][0-9][0-9][0-9]'
  AND upper(id) IN ('SUMMER-' || substr(name, -2), 'SUMMER-' || substr(name, -4))
  AND NOT EXISTS (SELECT 1 FROM courses WHERE cohort_id = cohorts.id)
  AND NOT EXISTS (SELECT 1 FROM assignments WHERE cohort_id = cohorts.id)
  AND NOT EXISTS (SELECT 1 FROM group_reservations WHERE cohort_id = cohorts.id)
  AND NOT EXISTS (
      SELECT 1 FROM scheduling_transactions WHERE json_extract(candidate, '$.cohort_id') = cohorts.id
  );
