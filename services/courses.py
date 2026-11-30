from uuid import uuid4

LECTURERS_SQL = """
SELECT l.id, l.name FROM lecturers l JOIN users u ON u.id = l.user_id
WHERE u.role = 'LECTURER'
"""


class CourseService:
    def __init__(self, database):
        self.database = database

    def form_options(self, current_lecturer=""):
        with self.database.transaction(write=False) as db:
            return {
                "cohorts": db.execute(
                    "SELECT id, name FROM cohorts ORDER BY name COLLATE NOCASE, id"
                ).fetchall(),
                "lecturers": db.execute(
                    LECTURERS_SQL + " AND (u.active = 1 OR l.id = ?) ORDER BY l.name COLLATE NOCASE, l.id",
                    (current_lecturer,),
                ).fetchall(),
            }

    def list_courses(self):
        return self.database.query(
            """SELECT c.id, c.name, c.enrolment, coalesce(l.name, 'Unassigned') AS lecturer,
                      coalesce(g.name, 'Unassigned') AS cohort,
                      CASE WHEN l.id IS NULL OR g.id IS NULL THEN 'UNASSIGNED' ELSE coalesce(s.state, 'PENDING') END AS state
               FROM courses c LEFT JOIN lecturers l ON l.id = c.lecturer_id AND l.user_id IS NOT NULL
               LEFT JOIN cohorts g ON g.id = c.cohort_id LEFT JOIN sessions s ON s.course_id = c.id
               ORDER BY c.id COLLATE NOCASE, c.id"""
        )

    def create_course(self, code, name, lecturer_id, cohort_id, enrolment):
        code = code.strip().upper()
        name = name.strip()
        if not 1 <= len(code) <= 32 or not 1 <= len(name) <= 120:
            return "Enter a course code of up to 32 characters and a name of up to 120 characters."
        if not 1 <= enrolment <= 2**63 - 1:
            return "Enter a positive enrolment count."

        with self.database.transaction() as db:
            if db.execute("SELECT 1 FROM courses WHERE id = ? COLLATE NOCASE", (code,)).fetchone():
                return "A course with this code already exists."
            error = self.validate_assignment(db, lecturer_id, cohort_id)
            if error:
                return error
            db.execute(
                "INSERT INTO courses (id, name, lecturer_id, cohort_id, enrolment) VALUES (?, ?, ?, ?, ?)",
                (code, name, lecturer_id or None, cohort_id or None, enrolment),
            )
            db.execute("INSERT INTO sessions (id, course_id) VALUES (?, ?)", (str(uuid4()), code))
        return None

    def get_course(self, course_id):
        rows = self.database.query(
            "SELECT id AS code, name, lecturer_id, cohort_id, enrolment FROM courses WHERE id = ?",
            (course_id,),
        )
        return rows[0] if rows else None

    def update_course(self, db, code, name, lecturer_id, cohort_id, enrolment):
        name = name.strip()
        if not 1 <= len(name) <= 120:
            return "Enter a course name of up to 120 characters."
        if not 1 <= enrolment <= 2**63 - 1:
            return "Enter a positive enrolment count."
        current = db.execute("SELECT lecturer_id FROM courses WHERE id = ?", (code,)).fetchone()
        if current is None:
            return "This course is no longer available."
        error = self.validate_assignment(db, lecturer_id, cohort_id, current["lecturer_id"])
        if error:
            return error
        db.execute(
            """UPDATE courses SET name = ?, lecturer_id = ?, cohort_id = ?, enrolment = ?, version = version + 1
               WHERE id = ?""",
            (name, lecturer_id or None, cohort_id or None, enrolment, code),
        )
        return None

    @staticmethod
    def validate_assignment(db, lecturer_id, cohort_id, current_lecturer=""):
        if lecturer_id and db.execute(
            LECTURERS_SQL + " AND l.id = ? AND (u.active = 1 OR l.id = ?)", (lecturer_id, current_lecturer)
        ).fetchone() is None:
            return "Choose a lecturer account."
        if cohort_id and not db.execute("SELECT 1 FROM cohorts WHERE id = ?", (cohort_id,)).fetchone():
            return "Choose an existing cohort."
        return None
