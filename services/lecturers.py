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
            slot_count = db.execute("SELECT count(*) FROM slots WHERE enabled = 1").fetchone()[0]
            available, unavailable = defaultdict(list), defaultdict(list)
            for slot in db.execute(
                """SELECT l.id, s.weekday, s.start_minute, s.end_minute, coalesce(a.allowed, 0) AS allowed
                   FROM lecturers l JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
                   CROSS JOIN slots s
                   LEFT JOIN lecturer_availability a ON a.lecturer_id = l.id AND a.slot_id = s.id
                   WHERE s.enabled = 1
                   ORDER BY s.weekday, s.start_minute"""
            ):
                day = DAYS[slot["weekday"] - 1]
                start, end = format_slot_time(slot["start_minute"]), format_slot_time(slot["end_minute"])
                times = available if slot["allowed"] else unavailable
                times[slot["id"]].append(f"{day} {start}–{end}")
        return [
            {
                **dict(lecturer), "slot_count": slot_count,
                "available": available[lecturer["id"]],
                "unavailable": unavailable[lecturer["id"]],
            }
            for lecturer in lecturers
        ]

    def availability(self, email):
        rows = self.database.query(
            """SELECT s.id, s.weekday, s.start_minute, s.end_minute, a.allowed,
                      EXISTS (SELECT 1 FROM assignments p WHERE p.lecturer_id = l.id
                              AND p.slot_id = s.id AND p.state = 'PUBLISHED') AS has_class
               FROM lecturers l JOIN users u ON u.id = l.user_id
               JOIN lecturer_availability a ON a.lecturer_id = l.id
               JOIN slots s ON s.id = a.slot_id AND s.enabled = 1
               WHERE u.email = ? AND u.role = 'LECTURER' AND u.active = 1
               ORDER BY s.weekday, s.start_minute""",
            (email,),
        )
        days = {day: [] for day in DAYS}
        for row in rows:
            days[DAYS[row["weekday"] - 1]].append({
                **dict(row), "start": format_slot_time(row["start_minute"]),
                "end": format_slot_time(row["end_minute"]),
            })
        return {day: slots for day, slots in days.items() if slots}
