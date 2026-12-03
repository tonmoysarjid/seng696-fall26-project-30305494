import json
from contextlib import nullcontext
from uuid import uuid4

from services.cohorts import STUDY_YEARS, can_assign_cohort, cohort_semester, cohort_study_year, current_term
from services.time_slots import DAYS, format_slot_time

LECTURERS_SQL = """
SELECT l.id, l.name FROM lecturers l JOIN users u ON u.id = l.user_id
WHERE u.role = 'LECTURER'
"""


class CourseService:
    def __init__(self, database):
        self.database = database

    def form_options(self, current_lecturer="", current_cohort=None):
        with self.database.transaction(write=False) as db:
            term = current_term(db)
            return {
                "cohorts": [
                    {**dict(row), "year": cohort_study_year(row["name"], term),
                     "semester": cohort_semester(row["name"], term)}
                    for row in db.execute("SELECT id, name FROM cohorts ORDER BY name COLLATE NOCASE, id")
                    if row["id"] == current_cohort or can_assign_cohort(row["name"], term)
                ],
                "study_years": STUDY_YEARS, "academic_term": term,
                "lecturers": db.execute(
                    LECTURERS_SQL + " AND (u.active = 1 OR l.id = ?) ORDER BY l.name COLLATE NOCASE, l.id",
                    (current_lecturer,),
                ).fetchall(),
            }

    def list_courses(self):
        return self.database.query(
            """SELECT c.id, c.name, c.enrolment, c.target_year, c.cohort_id, c.lecturer_id,
                      coalesce(l.name, 'Unassigned') AS lecturer,
                      coalesce(g.name, 'Unassigned') AS cohort,
                      CASE WHEN l.id IS NULL OR g.id IS NULL THEN 'UNASSIGNED' ELSE coalesce(s.state, 'PENDING') END AS state
               FROM courses c LEFT JOIN lecturers l ON l.id = c.lecturer_id AND l.user_id IS NOT NULL
               LEFT JOIN cohorts g ON g.id = c.cohort_id LEFT JOIN sessions s ON s.course_id = c.id
               WHERE c.deleted_at IS NULL
               ORDER BY c.id COLLATE NOCASE, c.id"""
        )

    def scheduling_result(self, code, epoch_id):
        rows = self.database.query(
            """SELECT c.id, c.name, a.publication_version, l.name AS lecturer, r.name AS room,
                      ts.weekday, ts.start_minute, ts.end_minute, u.reasons,
                      (SELECT e.reason FROM audit_events e WHERE e.transaction_id = a.transaction_id
                       AND e.event = 'LECTURER_ASSIGNED' LIMIT 1) AS agent_lecturer
               FROM courses c JOIN sessions s ON s.course_id = c.id
               JOIN scheduling_epochs run ON run.id = ? AND run.completed = 1
               LEFT JOIN assignments a ON a.session_id = s.id AND a.epoch_id = run.id
               LEFT JOIN unresolved_requests u ON u.session_id = s.id AND u.epoch_id = run.id
               LEFT JOIN lecturers l ON l.id = a.lecturer_id
               LEFT JOIN rooms r ON r.id = a.room_id
               LEFT JOIN slots ts ON ts.id = a.slot_id
               WHERE c.id = ? AND (a.id IS NOT NULL OR u.session_id IS NOT NULL)""",
            (epoch_id, code),
        )
        if not rows:
            return None
        result = dict(rows[0])
        result["reasons"] = json.loads(result["reasons"]) if result["reasons"] else []
        if result["weekday"]:
            start, end = (format_slot_time(result[key]) for key in ("start_minute", "end_minute"))
            result["placement"] = f"{DAYS[result['weekday'] - 1]} {start}–{end} · {result['room']}"
        return result

    def create_course(self, code, name, lecturer_id, cohort_id, enrolment, target_year=None, *, connection=None):
        code = code.strip().upper()
        name = name.strip()
        if not 1 <= len(code) <= 32 or not 1 <= len(name) <= 120:
            return "Enter a course code of up to 32 characters and a name of up to 120 characters."
        if not 1 <= enrolment <= 2**63 - 1:
            return "Enter a positive enrolment count."

        transaction = self.database.transaction() if connection is None else nullcontext(connection)
        with transaction as db:
            if db.execute("SELECT 1 FROM courses WHERE id = ? COLLATE NOCASE", (code,)).fetchone():
                return "This course code is already in use or retained in scheduling history."
            error = self.validate_assignment(db, lecturer_id, cohort_id, target_year)
            if error:
                return error
            db.execute(
                "INSERT INTO courses (id, name, lecturer_id, cohort_id, enrolment, target_year) VALUES (?, ?, ?, ?, ?, ?)",
                (code, name, lecturer_id or None, cohort_id or None, enrolment, target_year),
            )
            db.execute("INSERT INTO sessions (id, course_id) VALUES (?, ?)", (str(uuid4()), code))
        return None

    def get_course(self, course_id):
        rows = self.database.query(
            """SELECT id AS code, name, lecturer_id, cohort_id, enrolment, target_year
               FROM courses WHERE id = ? AND deleted_at IS NULL""",
            (course_id,),
        )
        return rows[0] if rows else None

    @staticmethod
    def remove_course(db, code):
        changed = db.execute(
            """UPDATE courses SET deleted_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                      lecturer_id = NULL, cohort_id = NULL, version = version + 1
               WHERE id = ? AND deleted_at IS NULL""",
            (code,),
        ).rowcount
        return None if changed else "This course is no longer available."

    def removal_result(self, code):
        rows = self.database.query(
            """WITH released AS (
                   SELECT a.transaction_id FROM assignments a JOIN sessions s ON s.id = a.session_id
                   JOIN audit_events e ON e.transaction_id = a.transaction_id
                   WHERE s.course_id = ? AND e.event = 'INVALIDATED' AND e.reason = 'COURSE_REMOVED'
               )
               SELECT c.id, c.name,
                      (SELECT count(*) FROM released) AS reservations,
                      (SELECT count(*) FROM outbox o WHERE o.delivered = 1 AND o.destination = 'lecturer@localhost'
                       AND json_extract(o.body, '$.action') = 'cancel'
                       AND json_extract(o.body, '$.transaction_id') IN (SELECT transaction_id FROM released)) AS lecturer_released,
                      (SELECT count(*) FROM outbox o WHERE o.delivered = 1 AND o.destination = 'room@localhost'
                       AND json_extract(o.body, '$.action') = 'cancel'
                       AND json_extract(o.body, '$.transaction_id') IN (SELECT transaction_id FROM released)) AS room_released
               FROM courses c WHERE c.id = ? AND c.deleted_at IS NOT NULL""",
            (code, code),
        )
        return rows[0] if rows else None

    @staticmethod
    def unassign_cohorts(db):
        changed = db.execute(
            "UPDATE courses SET cohort_id = NULL, version = version + 1 WHERE cohort_id IS NOT NULL"
        ).rowcount
        return None if changed else "No courses have a cohort assignment."

    @staticmethod
    def unassign_lecturers(db):
        changed = db.execute(
            "UPDATE courses SET lecturer_id = NULL, version = version + 1 WHERE lecturer_id IS NOT NULL"
        ).rowcount
        return None if changed else "No courses have a lecturer assignment."

    def update_course(self, db, code, name, lecturer_id, cohort_id, enrolment, target_year=None):
        name = name.strip()
        if not 1 <= len(name) <= 120:
            return "Enter a course name of up to 120 characters."
        if not 1 <= enrolment <= 2**63 - 1:
            return "Enter a positive enrolment count."
        current = db.execute(
            "SELECT lecturer_id, cohort_id, target_year FROM courses WHERE id = ? AND deleted_at IS NULL", (code,)
        ).fetchone()
        if current is None:
            return "This course is no longer available."
        error = self.validate_assignment(db, lecturer_id, cohort_id, target_year, current)
        if error:
            return error
        db.execute(
            """UPDATE courses SET name = ?, lecturer_id = ?, cohort_id = ?, enrolment = ?, target_year = ?, version = version + 1
               WHERE id = ?""",
            (name, lecturer_id or None, cohort_id or None, enrolment, target_year, code),
        )
        return None

    @staticmethod
    def validate_assignment(db, lecturer_id, cohort_id, target_year, current=None):
        if target_year is not None and target_year not in STUDY_YEARS and (
            current is None or target_year != current["target_year"]
        ):
            return "Choose a target study year from Year 1 to Year 4."
        current_lecturer = current["lecturer_id"] if current else None
        if lecturer_id and db.execute(
            LECTURERS_SQL + " AND l.id = ? AND (u.active = 1 OR l.id = ?)", (lecturer_id, current_lecturer)
        ).fetchone() is None:
            return "Choose a lecturer account."
        if cohort_id:
            cohort = db.execute("SELECT name FROM cohorts WHERE id = ?", (cohort_id,)).fetchone()
            if cohort is None:
                return "Choose an existing cohort."
            if current is None or (cohort_id, target_year) != (current["cohort_id"], current["target_year"]):
                term = current_term(db)
                if not can_assign_cohort(cohort["name"], term):
                    return "Choose an active cohort for the current term or leave the cohort blank."
                if target_year is not None and cohort_study_year(cohort["name"], term) != target_year:
                    return f"Choose a Year {target_year} cohort for the current term or leave the cohort blank."
        return None
