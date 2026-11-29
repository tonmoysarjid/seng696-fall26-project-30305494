import json

from services.time_slots import DAYS, format_slot_time
ACTIVITY_SQL = """
SELECT e.rowid AS sequence, e.actor, e.event, e.reason, e.timestamp, c.name AS course, t.round
FROM audit_events e LEFT JOIN scheduling_transactions t ON t.id = e.transaction_id
LEFT JOIN sessions s ON s.id = t.session_id LEFT JOIN courses c ON c.id = s.course_id
WHERE (? IS NULL OR e.actor = ?)
ORDER BY e.rowid DESC LIMIT 20
"""


class TimetableService:
    def __init__(self, database):
        self.database = database

    def load_demo(self):
        with self.database.transaction() as db:
            existing = db.execute(
                """SELECT EXISTS(SELECT 1 FROM courses UNION ALL SELECT 1 FROM lecturers WHERE user_id IS NULL
                                 UNION ALL SELECT 1 FROM rooms UNION ALL SELECT 1 FROM cohorts
                                 UNION ALL SELECT 1 FROM equipment)"""
            ).fetchone()[0]
            if existing:
                return "The sample data can only be loaded into an empty timetable."

            if not db.execute("SELECT 1 FROM slots LIMIT 1").fetchone():
                slots = [
                    (f"{day[:3].upper()}{minute // 60:02d}", weekday, minute, minute + 60)
                    for weekday, day in enumerate(DAYS, 1)
                    for minute in (540, 600, 660, 840)
                ]
                db.executemany("INSERT INTO slots (id, weekday, start_minute, end_minute) VALUES (?, ?, ?, ?)", slots)
            available_slots = {row["id"] for row in db.execute("SELECT id FROM slots WHERE enabled = 1")}
            if not available_slots:
                return "Add a time slot before loading sample courses."
            db.executemany(
                "INSERT INTO cohorts VALUES (?, ?)",
                (("G1", "Software Engineering"), ("G2", "Data & Distributed Systems")),
            )
            db.executemany(
                "INSERT INTO rooms (id, name, capacity) VALUES (?, ?, ?)",
                (("R1", "Room 101", 40), ("R2", "Room 202", 45), ("R3", "Room 303", 65)),
            )
            db.executemany("INSERT INTO equipment VALUES (?)", (("projector",), ("computers",)))
            db.executemany(
                "INSERT INTO room_equipment VALUES (?, ?)",
                (("R1", "projector"), ("R2", "projector"), ("R3", "projector"), ("R3", "computers")),
            )
            courses = (
                ("Software Design", "G1", 35, "MON09"),
                ("Requirements Engineering", "G1", 30, "MON09"),
                ("Data Management", "G2", 42, "MON09"),
                ("Distributed Systems", "G2", 55, "TUE10"),
                ("Software Testing", "G1", 38, "WED11"),
            )
            for index, (name, cohort, enrolment, preferred_slot) in enumerate(courses, 1):
                lecturer, course, session = f"L{index}", f"C{index}", f"S{index}"
                db.execute("INSERT INTO lecturers (id, name) VALUES (?, ?)", (lecturer, f"Lecturer {index}"))
                db.execute(
                    "INSERT INTO courses (id, name, lecturer_id, cohort_id, enrolment) VALUES (?, ?, ?, ?, ?)",
                    (course, name, lecturer, cohort, enrolment),
                )
                db.execute("INSERT INTO sessions (id, course_id) VALUES (?, ?)", (session, course))
                db.execute("INSERT INTO course_equipment VALUES (?, ?)", (course, "projector"))
                if preferred_slot in available_slots:
                    db.execute("INSERT INTO course_preferences VALUES (?, ?, 2)", (course, preferred_slot))
                db.executemany(
                    "INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed, preference) VALUES (?, ?, 1, ?)",
                    [(lecturer, slot_id, 2 if slot_id == preferred_slot else 1) for slot_id in sorted(available_slots)],
                )
            db.execute("INSERT INTO course_equipment VALUES ('C4', 'computers')")
        return None

    def dashboard(self, cohort_id, manager, lecturer_id=""):
        with self.database.transaction(write=False) as db:
            timetable = db.execute(
                """SELECT c.name AS course, l.name AS lecturer, r.name AS room, g.name AS cohort,
                          s.weekday, s.start_minute, s.end_minute
                   FROM assignments a JOIN sessions se ON se.id = a.session_id
                   JOIN courses c ON c.id = se.course_id JOIN lecturers l ON l.id = a.lecturer_id
                   JOIN rooms r ON r.id = a.room_id JOIN cohorts g ON g.id = a.cohort_id
                   JOIN slots s ON s.id = a.slot_id
                   JOIN lecturer_availability la ON la.lecturer_id = a.lecturer_id AND la.slot_id = a.slot_id
                   WHERE a.state = 'PUBLISHED' AND r.operational = 1 AND s.enabled = 1
                     AND (? = '' OR a.cohort_id = ?)
                     AND la.allowed = 1
                     AND (? = '' OR l.id = ?)
                   ORDER BY s.weekday, s.start_minute, r.name""",
                (cohort_id, cohort_id, lecturer_id, lecturer_id),
            ).fetchall()
            context = {
                "timetable": [
                    {**dict(row), "day": DAYS[row["weekday"] - 1],
                     "time": f"{format_slot_time(row['start_minute'])}–{format_slot_time(row['end_minute'])}"}
                    for row in timetable
                ],
                "cohorts": db.execute("SELECT id, name FROM cohorts ORDER BY name").fetchall(),
                "cohort_id": cohort_id,
                "lecturer_id": lecturer_id,
                "weekdays": DAYS,
                "timetable_periods": [
                    {
                        "start": row["start_minute"],
                        "end": row["end_minute"],
                        "label": f"{format_slot_time(row['start_minute'])}–{format_slot_time(row['end_minute'])}",
                    }
                    for row in db.execute(
                        "SELECT DISTINCT start_minute, end_minute FROM slots WHERE enabled = 1 ORDER BY start_minute, end_minute"
                    )
                ],
                "timetable_lecturers": db.execute(
                    """SELECT id, name FROM lecturers l
                       WHERE EXISTS (SELECT 1 FROM assignments a WHERE a.lecturer_id = l.id AND a.state = 'PUBLISHED')
                          OR (? AND EXISTS (SELECT 1 FROM users u WHERE u.id = l.user_id AND u.active = 1))
                       ORDER BY name COLLATE NOCASE, id""",
                    (manager,),
                ).fetchall(),
            }
            if manager:
                unresolved = db.execute(
                    """SELECT c.name AS course, u.reasons, u.attempt_count
                       FROM unresolved_requests u JOIN sessions s ON s.id = u.session_id
                       JOIN courses c ON c.id = s.course_id
                       WHERE s.state = 'UNRESOLVED' AND u.epoch_id = (
                           SELECT max(epoch_id) FROM unresolved_requests WHERE session_id = s.id
                       ) ORDER BY c.name"""
                ).fetchall()
                context.update(
                    session_count=db.execute("SELECT count(*) FROM sessions").fetchone()[0],
                    publication=db.execute("SELECT max(version) FROM publications").fetchone()[0],
                    rooms=db.execute("SELECT id, name FROM rooms WHERE operational = 1 ORDER BY name").fetchall(),
                    lecturers=db.execute("SELECT id, name FROM lecturers ORDER BY name").fetchall(),
                    account_lecturers=db.execute(
                        """SELECT l.id, l.name FROM lecturers l JOIN users u ON u.id = l.user_id
                           WHERE u.role = 'LECTURER' AND u.active = 1 ORDER BY l.name COLLATE NOCASE, l.id"""
                    ).fetchall(),
                    courses=db.execute(
                        """SELECT c.id, c.name, l.name AS lecturer FROM courses c
                           JOIN lecturers l ON l.id = c.lecturer_id ORDER BY c.name"""
                    ).fetchall(),
                    slots=[
                        {"id": row["id"], "label": f"{DAYS[row['weekday'] - 1]} {format_slot_time(row['start_minute'])}"}
                        for row in db.execute(
                            "SELECT id, weekday, start_minute FROM slots WHERE enabled = 1 ORDER BY weekday, start_minute"
                        )
                    ],
                    unresolved=[{**dict(row), "reasons": json.loads(row["reasons"])} for row in unresolved],
                    trace=db.execute(ACTIVITY_SQL, (None, None)).fetchall(),
                )
            return context

    def agent_activity(self, agent=None):
        return [dict(row) for row in self.database.query(ACTIVITY_SQL, (agent, agent))]

    def latest_agent_activity(self):
        return {
            row["actor"]: dict(row)
            for row in self.database.query(
                """SELECT e.rowid AS sequence, e.actor, e.event, e.timestamp, e.reason, c.name AS course
                   FROM audit_events e
                   JOIN (SELECT max(rowid) AS event_id FROM audit_events GROUP BY actor) latest
                     ON latest.event_id = e.rowid
                   LEFT JOIN scheduling_transactions t ON t.id = e.transaction_id
                   LEFT JOIN sessions s ON s.id = t.session_id
                   LEFT JOIN courses c ON c.id = s.course_id"""
            )
        }
