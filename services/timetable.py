import json
from datetime import datetime, timedelta, timezone

from services.cohorts import can_assign_cohort, cohort_code, cohort_semester, cohort_study_year, current_term, year_label
from services.time_slots import DAYS, format_slot_time

MDT = timezone(timedelta(hours=-6), "MDT")
ACTIVITY_SQL = """
SELECT e.rowid AS sequence, e.actor, e.event, e.reason, e.timestamp, c.name AS course, t.round, t.epoch_id
FROM audit_events e LEFT JOIN scheduling_transactions t ON t.id = e.transaction_id
LEFT JOIN sessions s ON s.id = t.session_id LEFT JOIN courses c ON c.id = s.course_id
WHERE (? IS NULL OR e.actor = ?)
ORDER BY e.rowid DESC LIMIT 20
"""


def activity_with_local_time(row):
    timestamp = datetime.fromisoformat(row["timestamp"]).astimezone(MDT)
    return {**dict(row), "local_time": timestamp.strftime("%H:%M:%S %Z")}


def published_sessions(db):
    return {
        row["session_id"]: dict(row)
        for row in db.execute(
            """SELECT a.session_id, c.name AS course, r.name AS room, l.name AS lecturer, a.lecturer_id, g.name AS cohort,
                      s.weekday, s.start_minute, s.end_minute
               FROM assignments a JOIN sessions se ON se.id = a.session_id
               JOIN courses c ON c.id = se.course_id JOIN lecturers l ON l.id = a.lecturer_id
               JOIN rooms r ON r.id = a.room_id JOIN cohorts g ON g.id = a.cohort_id
               JOIN slots s ON s.id = a.slot_id
               WHERE a.state = 'PUBLISHED' ORDER BY c.name COLLATE NOCASE, a.session_id"""
        )
    }


class TimetableService:
    def __init__(self, database):
        self.database = database

    def load_demo(self):
        with self.database.transaction() as db:
            existing = db.execute(
                """SELECT EXISTS(SELECT 1 FROM courses UNION ALL SELECT 1 FROM cohorts)"""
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
            demo_cohorts = ("Fall 2023", "Fall 2024")
            fall_23, fall_24 = map(cohort_code, demo_cohorts)
            db.executemany(
                "INSERT INTO cohorts (id, name) VALUES (?, ?)",
                ((cohort_code(session), session) for session in demo_cohorts),
            )
            db.executemany(
                "INSERT INTO equipment VALUES (?) ON CONFLICT(name) DO NOTHING",
                (("projector",), ("computers",)),
            )
            for room_id, name, capacity in (("R1", "Room 101", 40), ("R2", "Room 202", 45), ("R3", "Room 303", 65)):
                added = db.execute(
                    """INSERT INTO rooms (id, name, capacity)
                       SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM rooms WHERE id = ? COLLATE NOCASE)""",
                    (room_id, name, capacity, room_id),
                ).rowcount
                if added:
                    db.execute("INSERT INTO room_equipment VALUES (?, 'projector')", (room_id,))
                    if room_id == "R3":
                        db.execute("INSERT INTO room_equipment VALUES (?, 'computers')", (room_id,))
            courses = (
                ("Software Design", fall_23, 35, "MON09"),
                ("Requirements Engineering", fall_23, 30, "MON09"),
                ("Data Management", fall_24, 42, "MON09"),
                ("Distributed Systems", fall_24, 55, "TUE10"),
                ("Software Testing", fall_23, 38, "WED11"),
            )
            for index, (name, cohort, enrolment, preferred_slot) in enumerate(courses, 1):
                course, session = f"C{index}", f"S{index}"
                db.execute(
                    "INSERT INTO courses (id, name, cohort_id, enrolment) VALUES (?, ?, ?, ?)",
                    (course, name, cohort, enrolment),
                )
                db.execute("INSERT INTO sessions (id, course_id) VALUES (?, ?)", (session, course))
                db.execute("INSERT INTO course_equipment VALUES (?, ?)", (course, "projector"))
                if preferred_slot in available_slots:
                    db.execute("INSERT INTO course_preferences VALUES (?, ?, 2)", (course, preferred_slot))
            db.execute("INSERT INTO course_equipment VALUES ('C4', 'computers')")
        return None

    def dashboard(self, cohort_id, manager, lecturer_id="", *, epoch_id=None, lecturer_email=None):
        with self.database.transaction(write=False) as db:
            term = current_term(db)
            timetable = db.execute(
                """SELECT c.name AS course, l.name AS lecturer, r.name AS room, g.name AS cohort,
                          c.enrolment, r.capacity AS room_capacity,
                          s.weekday, s.start_minute, s.end_minute
                   FROM assignments a JOIN sessions se ON se.id = a.session_id
                   JOIN courses c ON c.id = se.course_id JOIN lecturers l ON l.id = a.lecturer_id
                   JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER' AND u.active = 1
                   JOIN rooms r ON r.id = a.room_id JOIN cohorts g ON g.id = a.cohort_id
                   JOIN slots s ON s.id = a.slot_id
                   JOIN lecturer_availability la ON la.lecturer_id = a.lecturer_id AND la.slot_id = a.slot_id
                   WHERE a.state = 'PUBLISHED' AND r.operational = 1 AND s.enabled = 1
                     AND r.capacity >= c.enrolment
                     AND a.lecturer_id = c.lecturer_id AND a.cohort_id = c.cohort_id
                     AND (? = '' OR a.cohort_id = ?)
                     AND la.allowed = 1
                     AND (? = '' OR l.id = ?)
                     AND (? IS NULL OR u.email = ?)
                   ORDER BY s.weekday, s.start_minute, r.name""",
                (cohort_id, cohort_id, lecturer_id, lecturer_id, lecturer_email, lecturer_email),
            ).fetchall()
            context = {
                "academic_term": term,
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
                    """SELECT l.id, l.name FROM lecturers l JOIN users u ON u.id = l.user_id
                       WHERE u.role = 'LECTURER' AND u.active = 1
                         AND ((? AND u.active = 1) OR EXISTS (
                             SELECT 1 FROM assignments a JOIN sessions s ON s.id = a.session_id
                             JOIN courses c ON c.id = s.course_id
                             WHERE a.lecturer_id = l.id AND a.state = 'PUBLISHED' AND c.lecturer_id = l.id
                         ))
                       ORDER BY l.name COLLATE NOCASE, l.id""",
                    (manager,),
                ).fetchall(),
            }
            if manager:
                run = db.execute(
                    "SELECT timetable_changes FROM scheduling_epochs WHERE id = ? AND completed = 1",
                    (epoch_id,),
                ).fetchone()
                changes = json.loads(run["timetable_changes"]) if run and run["timetable_changes"] is not None else None
                for change in changes or ():
                    for assignment in (change["before"], change["after"]):
                        if assignment:
                            assignment["day"] = DAYS[assignment["weekday"] - 1]
                            start = format_slot_time(assignment["start_minute"])
                            end = format_slot_time(assignment["end_minute"])
                            assignment["time"] = f"{start}–{end}"
                unresolved = db.execute(
                    """SELECT c.id AS course_id, c.name AS course, c.target_year, u.epoch_id, s.id AS session_id,
                              l.name AS lecturer, g.name AS cohort, u.reasons, u.attempt_count
                       FROM unresolved_requests u JOIN sessions s ON s.id = u.session_id
                       JOIN courses c ON c.id = s.course_id
                       LEFT JOIN lecturers l ON l.id = c.lecturer_id
                       LEFT JOIN cohorts g ON g.id = c.cohort_id
                       WHERE s.state = 'UNRESOLVED' AND c.deleted_at IS NULL AND u.epoch_id = (
                           SELECT max(epoch_id) FROM unresolved_requests WHERE session_id = s.id
                       ) ORDER BY c.name COLLATE NOCASE, c.id"""
                ).fetchall()
                context.update(
                    timetable_changes=changes,
                    lecturer_transfers=sum(
                        1 for change in changes or ()
                        if change["before"] and change["after"]
                        and change["before"].get("lecturer_id", change["before"]["lecturer"])
                        != change["after"].get("lecturer_id", change["after"]["lecturer"])
                    ),
                    scheduling_cohorts=[
                        {**dict(cohort), "year_label": year_label(cohort["name"], term),
                         "semester": cohort_semester(cohort["name"], term), "year": cohort_study_year(cohort["name"], term)}
                        for cohort in context["cohorts"]
                        if can_assign_cohort(cohort["name"], term)
                    ],
                    session_count=db.execute(
                        "SELECT count(*) FROM sessions s JOIN courses c ON c.id = s.course_id WHERE c.deleted_at IS NULL"
                    ).fetchone()[0],
                    publication=db.execute("SELECT max(version) FROM publications").fetchone()[0],
                    rooms=db.execute("SELECT id, name FROM rooms WHERE operational = 1 ORDER BY name").fetchall(),
                    courses_without_lecturer=db.execute(
                        "SELECT count(*) FROM courses WHERE lecturer_id IS NULL AND deleted_at IS NULL"
                    ).fetchone()[0],
                    account_lecturers=db.execute(
                        """SELECT l.id, l.name,
                                  (SELECT count(*) FROM courses c WHERE c.lecturer_id = l.id) AS course_count
                           FROM lecturers l JOIN users u ON u.id = l.user_id
                           WHERE u.role = 'LECTURER' AND u.active = 1 ORDER BY l.name COLLATE NOCASE, l.id"""
                    ).fetchall(),
                    courses=db.execute(
                        """SELECT c.id, c.name, coalesce(l.name, 'Unassigned') AS lecturer FROM courses c
                           LEFT JOIN lecturers l ON l.id = c.lecturer_id AND l.user_id IS NOT NULL
                           WHERE c.deleted_at IS NULL ORDER BY c.name"""
                    ).fetchall(),
                    slots=[
                        {"id": row["id"], "label": f"{DAYS[row['weekday'] - 1]} {format_slot_time(row['start_minute'])}"}
                        for row in db.execute(
                            "SELECT id, weekday, start_minute FROM slots WHERE enabled = 1 ORDER BY weekday, start_minute"
                        )
                    ],
                    unresolved=[{**dict(row), "reasons": json.loads(row["reasons"])} for row in unresolved],
                    trace=[activity_with_local_time(row) for row in db.execute(ACTIVITY_SQL, (None, None))],
                )
            return context

    def agent_activity(self, agent=None):
        return [activity_with_local_time(row) for row in self.database.query(ACTIVITY_SQL, (agent, agent))]

    def latest_agent_activity(self):
        return {
            row["actor"]: activity_with_local_time(row)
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
