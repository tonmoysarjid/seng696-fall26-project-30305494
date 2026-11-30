from datetime import datetime
from zoneinfo import ZoneInfo


ENTRY_TERMS = {"Winter": 1, "Spring": 5, "Summer": 7, "Fall": 9}
FIRST_ENTRY_YEAR = 2023


def calgary_date():
    return datetime.now(ZoneInfo("America/Edmonton")).date()


def entry_sessions(today):
    return [
        f"{term} {year}"
        for year in range(FIRST_ENTRY_YEAR, today.year + 2)
        for term in ENTRY_TERMS
        if year > FIRST_ENTRY_YEAR or term == "Fall"
    ]


def year_label(session, today):
    term, _, year = session.partition(" ")
    if term not in ENTRY_TERMS or not year.isascii() or not year.isdecimal() or len(year) != 4:
        return "—"
    entry_year, entry_month = int(year), ENTRY_TERMS[term]
    if (entry_year, entry_month) > (today.year, today.month):
        return "Upcoming"
    current_academic_year = today.year - (today.month < ENTRY_TERMS["Fall"])
    entry_academic_year = entry_year - (term != "Fall")
    return f"Year {current_academic_year - entry_academic_year + 1}"


class CohortService:
    def __init__(self, database):
        self.database = database

    def list_cohorts(self):
        rows = self.database.query(
            """SELECT g.id, g.name, count(c.id) AS course_count
               FROM cohorts g LEFT JOIN courses c ON c.cohort_id = g.id
               GROUP BY g.id ORDER BY g.name COLLATE NOCASE, g.id"""
        )
        today = calgary_date()
        return [{**dict(row), "year_label": year_label(row["name"], today)} for row in rows]

    def get_cohort(self, cohort_id):
        rows = self.database.query("SELECT id, name FROM cohorts WHERE id = ?", (cohort_id,))
        return rows[0] if rows else None

    def save_cohort(self, code, name, *, edit=False):
        name = name.strip()
        current = self.get_cohort(code) if edit else None
        if name not in entry_sessions(calgary_date()) and (current is None or name != current["name"]):
            return "Choose an entry session from Fall 2023 onward."
        if edit:
            changed = self.database.execute("UPDATE cohorts SET name = ? WHERE id = ?", (name, code))
            return None if changed else "This cohort is no longer available."

        code = code.strip().upper()
        if not 1 <= len(code) <= 32:
            return "Enter a cohort code of up to 32 characters."
        with self.database.transaction() as db:
            if db.execute("SELECT 1 FROM cohorts WHERE id = ? COLLATE NOCASE", (code,)).fetchone():
                return "A cohort with this code already exists."
            db.execute("INSERT INTO cohorts (id, name) VALUES (?, ?)", (code, name))
        return None
