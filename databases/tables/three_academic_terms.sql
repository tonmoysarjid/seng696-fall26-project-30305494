CREATE TABLE consolidated_academic_term (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL CHECK (name IN ('Fall', 'Winter', 'Summer')),
    year INTEGER NOT NULL CHECK (year BETWEEN 2023 AND 9999)
) STRICT;

INSERT INTO consolidated_academic_term (id, name, year)
SELECT id, CASE name WHEN 'Spring' THEN 'Summer' ELSE name END, year FROM academic_term;

DROP TABLE academic_term;
ALTER TABLE consolidated_academic_term RENAME TO academic_term;
