from contextlib import nullcontext
from datetime import UTC, datetime

from services.local_time import calgary_time


TERM_START_MONTHS = {"Winter": 1, "Fall": 9}
ACADEMIC_TERMS = ("Fall", "Winter")
FIRST_ENTRY_YEAR = 2023
STUDY_YEARS = range(1, 5)
TERM_MONTHS = tuple(TERM_START_MONTHS.values())
MAX_SEMESTERS = len(STUDY_YEARS) * len(TERM_MONTHS)


def cohort_code(session):
    term, year = session.split()
    return f"{term.upper()}-{year[-2:]}"


def calgary_date():
    return calgary_time(datetime.now(UTC)).date()


def entry_sessions(today):
    return sessions_through_year(today.year + 1)


def sessions_through_year(last_year):
    return [
        f"{term} {year}"
        for year in range(FIRST_ENTRY_YEAR, last_year + 1)
        for term in TERM_START_MONTHS
        if year > FIRST_ENTRY_YEAR or term == "Fall"
    ]


def session_start(session):
    term, _, year = session.strip().title().partition(" ")
    # Linked legacy cohorts start their regular semester count in the following Fall.
    month = TERM_START_MONTHS.get("Fall" if term in ("Spring", "Summer") else term)
    if month is None or not year.isascii() or not year.isdecimal() or len(year) != 4:
        return None
    return int(year), month


def current_term(db):
    configured = db.execute("SELECT name, year FROM academic_term WHERE id = 1").fetchone()
    if configured:
        return f"{configured['name']} {configured['year']}"
    today = calgary_date()
    return next(f"{term} {today.year}" for term, month in reversed(TERM_START_MONTHS.items()) if month <= today.month)


def cohort_study_year(session, term):
    semester = cohort_semester(session, term)
    return (semester - 1) // len(TERM_MONTHS) + 1 if semester else None


def year_label(session, term):
    year = cohort_study_year(session, term)
    if year is not None:
        return f"Year {year}"
    start = session_start(session)
    current = session_start(term)
    if start is None or current is None:
        return "—"
    return "Upcoming" if start > current else "Completed"


def cohort_semester(session, term):
    start = session_start(session)
    current = session_start(term)
    if start is None or current is None or start > current:
        return None
    years_elapsed = (current[0] - start[0]) * len(TERM_MONTHS)
    terms_elapsed = TERM_MONTHS.index(current[1]) - TERM_MONTHS.index(start[1])
    semester = years_elapsed + terms_elapsed + 1
    return semester if semester <= MAX_SEMESTERS else None


def can_assign_cohort(session, term):
    entry_term = session.strip().title().partition(" ")[0]
    if entry_term in ("Spring", "Summer") and session_start(session) is not None:
        return False
    return session_start(session) is None or cohort_semester(session, term) is not None


class CohortService:
    def __init__(self, database):
        self.database = database

    def list_cohorts(self):
        with self.database.transaction(write=False) as db:
            term = current_term(db)
            rows = db.execute(
                """SELECT g.id, g.name, count(c.id) AS course_count
                   FROM cohorts g LEFT JOIN courses c ON c.cohort_id = g.id
                   GROUP BY g.id ORDER BY g.name COLLATE NOCASE, g.id"""
            ).fetchall()
        rows.sort(key=lambda row: session_start(row["name"]) or (9999, 13))
        return term, [
            {**dict(row), "year_label": year_label(row["name"], term), "semester": cohort_semester(row["name"], term)}
            for row in rows
        ]

    def set_current_term(self, name, year, *, connection=None):
        term = session_start(f"{name} {year}")
        transaction = self.database.transaction() if connection is None else nullcontext(connection)
        with transaction as db:
            db.execute(
                """INSERT INTO academic_term (id, name, year) VALUES (1, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET name = excluded.name, year = excluded.year""",
                (name, year),
            )
            existing = db.execute("SELECT id, name FROM cohorts").fetchall()
            known_sessions = {row["name"].strip().casefold() for row in existing}
            used_ids = {row["id"].casefold() for row in existing}
            new_cohorts = []
            for session in sessions_through_year(year):
                start = session_start(session)
                if start > term:
                    break
                if session.casefold() in known_sessions:
                    continue
                base = cohort_code(session)
                code = base
                suffix = 2
                while code.casefold() in used_ids:
                    code = f"{base}-{suffix}"
                    suffix += 1
                used_ids.add(code.casefold())
                new_cohorts.append((code, session))
            db.executemany("INSERT INTO cohorts (id, name) VALUES (?, ?)", new_cohorts)

    def get_cohort(self, cohort_id):
        rows = self.database.query("SELECT id, name FROM cohorts WHERE id = ?", (cohort_id,))
        return rows[0] if rows else None

    def save_cohort(self, code, name, *, edit=False, connection=None):
        name = name.strip()
        transaction = self.database.transaction() if connection is None else nullcontext(connection)
        with transaction as db:
            current = db.execute("SELECT name FROM cohorts WHERE id = ?", (code,)).fetchone() if edit else None
            if name not in entry_sessions(calgary_date()) and (current is None or name != current["name"]):
                return "Choose an entry session from Fall 2023 onward."
            if edit:
                changed = db.execute("UPDATE cohorts SET name = ? WHERE id = ?", (name, code)).rowcount
                return None if changed else "This cohort is no longer available."

            code = code.strip().upper()
            if not 1 <= len(code) <= 32:
                return "Enter a cohort code of up to 32 characters."
            if db.execute("SELECT 1 FROM cohorts WHERE id = ? COLLATE NOCASE", (code,)).fetchone():
                return "A cohort with this code already exists."
            db.execute("INSERT INTO cohorts (id, name) VALUES (?, ?)", (code, name))
        return None
