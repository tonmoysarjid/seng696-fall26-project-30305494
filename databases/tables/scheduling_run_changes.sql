ALTER TABLE scheduling_epochs ADD COLUMN timetable_changes TEXT
    CHECK (timetable_changes IS NULL OR (json_valid(timetable_changes) AND json_type(timetable_changes) = 'array'));
