ALTER TABLE users ADD COLUMN full_name TEXT CHECK (length(full_name) BETWEEN 1 AND 120);
