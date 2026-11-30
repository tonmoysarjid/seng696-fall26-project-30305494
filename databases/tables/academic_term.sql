CREATE TABLE academic_term (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL CHECK (name IN ('Fall', 'Winter', 'Spring', 'Summer')),
    year INTEGER NOT NULL CHECK (year BETWEEN 2023 AND 9999)
) STRICT;

ALTER TABLE courses ADD COLUMN target_year INTEGER CHECK (target_year BETWEEN 1 AND 5);
