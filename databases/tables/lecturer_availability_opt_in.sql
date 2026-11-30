-- Existing rows with no saved availability change used the former default.
UPDATE lecturer_availability SET allowed = 0
WHERE allowed = 1 AND version = 0;

DROP TRIGGER create_lecturer_from_account;
CREATE TRIGGER create_lecturer_from_account
AFTER INSERT ON users
WHEN NEW.role = 'LECTURER'
BEGIN
    INSERT INTO lecturers (id, name, user_id)
    VALUES ('user:' || NEW.id, coalesce(NEW.full_name, NEW.email), NEW.id);

    INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
    SELECT 'user:' || NEW.id, id, 0 FROM slots WHERE enabled = 1;
END;

DROP TRIGGER initialize_lecturer_slot;
CREATE TRIGGER initialize_lecturer_slot
AFTER INSERT ON slots
WHEN NEW.enabled = 1
BEGIN
    INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed)
    SELECT id, NEW.id, 0 FROM lecturers WHERE user_id IS NOT NULL;
END;
