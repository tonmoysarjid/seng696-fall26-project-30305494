import json
from collections import defaultdict

from services.time_slots import DAYS, format_slot_time

BOOKED_SLOT = """EXISTS (
    SELECT 1 FROM assignments p WHERE p.lecturer_id = l.id
      AND p.slot_id = s.id AND p.state IN ('COMMITTED', 'PUBLISHED')
)"""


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
            free = defaultdict(lambda: defaultdict(list))
            free_ids = defaultdict(set)
            booked = defaultdict(int)
            for slot in db.execute(
                f"""SELECT l.id, u.active, a.allowed, s.id AS slot_id, s.weekday,
                           s.start_minute, s.end_minute, {BOOKED_SLOT} AS booked
                   FROM lecturers l JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
                   JOIN lecturer_availability a ON a.lecturer_id = l.id
                   JOIN slots s ON s.id = a.slot_id AND s.enabled = 1
                   ORDER BY s.weekday, s.start_minute"""
            ):
                booked[slot["id"]] += slot["booked"]
                if not slot["allowed"]:
                    continue
                day = DAYS[slot["weekday"] - 1]
                start, end = format_slot_time(slot["start_minute"]), format_slot_time(slot["end_minute"])
                available[slot["id"]][day].append(f"{start}–{end}")
                if not slot["booked"] and slot["active"]:
                    free[slot["id"]][day].append(f"{start}–{end}")
                    free_ids[slot["id"]].add(slot["slot_id"])
        return [
            {**dict(lecturer), "available_by_day": available[lecturer["id"]],
             "available_count": sum(map(len, available[lecturer["id"]].values())),
             "booked_count": booked[lecturer["id"]],
             "free_by_day": free[lecturer["id"]], "free_slot_ids": free_ids[lecturer["id"]]}
            for lecturer in lecturers
        ]

    def enabled_slots(self):
        return [
            {"id": row["id"], "label": f"{DAYS[row['weekday'] - 1]} "
             f"{format_slot_time(row['start_minute'])}–{format_slot_time(row['end_minute'])}"}
            for row in self.database.query(
                "SELECT id, weekday, start_minute, end_minute FROM slots WHERE enabled = 1 ORDER BY weekday, start_minute"
            )
        ]

    def availability_changes(self, lecturer_id, epoch_id):
        rows = self.database.query(
            "SELECT timetable_changes FROM scheduling_epochs WHERE id = ? AND completed = 1", (epoch_id,),
        )
        if not rows or rows[0]["timetable_changes"] is None:
            return None
        changes = []
        for change in json.loads(rows[0]["timetable_changes"]):
            own = {
                side: placement for side in ("before", "after")
                if (placement := change[side]) and placement.get("lecturer_id") == lecturer_id
            }
            if own:
                for placement in own.values():
                    placement["day"] = DAYS[placement["weekday"] - 1]
                    start = format_slot_time(placement["start_minute"])
                    end = format_slot_time(placement["end_minute"])
                    placement["time"] = f"{start}–{end}"
                changes.append({"course": next(iter(own.values()))["course"], **own})
        return changes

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
            f"""SELECT s.id, s.weekday, s.start_minute, s.end_minute, a.allowed, {BOOKED_SLOT} AS has_class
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
