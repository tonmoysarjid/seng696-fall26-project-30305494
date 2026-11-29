ALTER TABLE lecturers ADD COLUMN user_id INTEGER REFERENCES users (id) ON DELETE SET NULL;
CREATE UNIQUE INDEX lecturer_user_account ON lecturers (user_id) WHERE user_id IS NOT NULL;

INSERT INTO lecturers (id, name, user_id)
SELECT 'user:' || id, coalesce(full_name, email), id FROM users WHERE role = 'LECTURER';

INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
SELECT l.id, s.id, 1 FROM lecturers l CROSS JOIN slots s WHERE l.user_id IS NOT NULL;

CREATE TRIGGER create_lecturer_from_account
AFTER INSERT ON users
WHEN NEW.role = 'LECTURER'
BEGIN
    INSERT INTO lecturers (id, name, user_id)
    VALUES ('user:' || NEW.id, coalesce(NEW.full_name, NEW.email), NEW.id);

    INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
    SELECT 'user:' || NEW.id, id, 1 FROM slots;
END;

CREATE TRIGGER update_lecturer_name_from_account
AFTER UPDATE OF full_name, email ON users
WHEN NEW.role = 'LECTURER'
BEGIN
    UPDATE lecturers SET name = coalesce(NEW.full_name, NEW.email) WHERE user_id = NEW.id;
END;

CREATE TRIGGER initialize_account_lecturer_slot
AFTER INSERT ON slots
BEGIN
    INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
    SELECT id, NEW.id, 1 FROM lecturers WHERE user_id IS NOT NULL;
END;
