from collections import defaultdict

from services.time_slots import DAYS, format_slot_time


class LecturerService:
    def __init__(self, database):
        self.database = database

    def list_lecturers(self):
        with self.database.transaction(write=False) as db:
            lecturers = db.execute(
                """SELECT l.id, l.name, u.email, u.active, count(c.id) AS course_count
                   FROM lecturers l JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
                   LEFT JOIN courses c ON c.lecturer_id = l.id
                   GROUP BY l.id
                   ORDER BY u.active DESC, l.name COLLATE NOCASE, u.email COLLATE NOCASE, l.id"""
            ).fetchall()
            available = defaultdict(lambda: defaultdict(list))
            for slot in db.execute(
                """SELECT l.id, s.weekday, s.start_minute, s.end_minute
                   FROM lecturers l JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
                   JOIN lecturer_availability a ON a.lecturer_id = l.id AND a.allowed = 1
                   JOIN slots s ON s.id = a.slot_id AND s.enabled = 1
                   ORDER BY s.weekday, s.start_minute"""
            ):
                day = DAYS[slot["weekday"] - 1]
                start, end = format_slot_time(slot["start_minute"]), format_slot_time(slot["end_minute"])
                available[slot["id"]][day].append(f"{start}–{end}")
        return [
            {**dict(lecturer), "available_by_day": available[lecturer["id"]]}
            for lecturer in lecturers
        ]

    def lecturer(self, *, lecturer_id=None, email=None):
        rows = self.database.query(
            """SELECT l.id, l.name, u.active FROM lecturers l
               JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
               WHERE (? IS NOT NULL AND l.id = ?) OR (? IS NOT NULL AND u.email = ?)""",
            (lecturer_id, lecturer_id, email, email),
        )
        return rows[0] if rows else None

    def availability(self, lecturer_id):
        rows = self.database.query(
            """SELECT s.id, s.weekday, s.start_minute, s.end_minute, a.allowed,
                      EXISTS (SELECT 1 FROM assignments p WHERE p.lecturer_id = l.id
                              AND p.slot_id = s.id AND p.state = 'PUBLISHED') AS has_class
               FROM lecturers l JOIN lecturer_availability a ON a.lecturer_id = l.id
               JOIN slots s ON s.id = a.slot_id AND s.enabled = 1
               WHERE l.id = ?
               ORDER BY s.weekday, s.start_minute""",
            (lecturer_id,),
        )
        days = {day: [] for day in DAYS}
        for row in rows:
            days[DAYS[row["weekday"] - 1]].append({
                **dict(row), "start": format_slot_time(row["start_minute"]),
                "end": format_slot_time(row["end_minute"]),
            })
        return {day: slots for day, slots in days.items() if slots}
