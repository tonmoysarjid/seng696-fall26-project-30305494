ALTER TABLE cohorts ADD COLUMN semester_number INTEGER CHECK (semester_number BETWEEN 1 AND 8);
ALTER TABLE cohorts ADD COLUMN study_year INTEGER
    GENERATED ALWAYS AS ((semester_number - 1) / 2 + 1) VIRTUAL;

UPDATE cohorts SET semester_number = 1 WHERE id = 'G1' AND name = 'FALL 26';
UPDATE cohorts SET semester_number = 2 WHERE id = 'G2' AND name = 'WINTER 27';
