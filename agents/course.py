import asyncio
import json
from uuid import uuid4

from agents.messaging import MessageAgent
from services.cohorts import can_assign_cohort, cohort_study_year, current_term

AVAILABLE_LECTURER_SLOTS = """
FROM sessions s0 JOIN courses c ON c.id = s0.course_id
JOIN lecturers l ON (l.id = c.lecturer_id OR (c.lecturer_id IS NULL AND ?))
JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
             AND (c.lecturer_id IS NOT NULL OR u.active = 1)
JOIN lecturer_availability a ON a.lecturer_id = l.id AND a.allowed = 1
JOIN slots s ON s.id = a.slot_id AND s.enabled = 1
"""

CANDIDATES_SQL = f"""
SELECT s.id AS slot_id, r.id AS room_id, l.id AS lecturer_id, g.id AS cohort_id,
       r.version AS room_version, l.version AS lecturer_version
{AVAILABLE_LECTURER_SLOTS}
JOIN cohorts g ON (g.id = c.cohort_id OR (c.cohort_id IS NULL AND g.id IN (SELECT value FROM json_each(?))))
JOIN rooms r ON r.operational = 1 AND r.capacity >= c.enrolment
LEFT JOIN course_preferences p ON p.course_id = c.id AND p.slot_id = s.id
WHERE s0.id = ?
  AND NOT EXISTS (SELECT 1 FROM room_unavailability u WHERE u.room_id = r.id AND u.slot_id = s.id)
  AND NOT EXISTS (
      SELECT equipment_name FROM course_equipment WHERE course_id = c.id
      EXCEPT SELECT equipment_name FROM room_equipment WHERE room_id = r.id
  )
  AND NOT EXISTS (
      SELECT 1 FROM resource_holds h
      WHERE h.slot_id = s.id AND (h.room_id = r.id OR h.lecturer_id = l.id)
        AND (h.state IN ('PREPARED', 'COMMITTED')
             OR (h.state = 'HELD' AND julianday(h.expires_at) > julianday('now')))
  )
  AND NOT EXISTS (
      SELECT 1 FROM group_reservations gr WHERE gr.cohort_id = g.id AND gr.slot_id = s.id
        AND gr.state IN ('HELD', 'PREPARED', 'COMMITTED')
  )
ORDER BY CASE WHEN c.lecturer_id IS NULL THEN (SELECT count(*) FROM courses WHERE lecturer_id = l.id) ELSE 0 END,
         CASE WHEN c.cohort_id IS NULL THEN (SELECT count(*) FROM courses WHERE cohort_id = g.id) ELSE 0 END,
         a.preference + coalesce(p.preference, 1) DESC,
         r.capacity - c.enrolment, s.weekday, s.start_minute, r.id, l.id, g.id
"""


class CourseAgent(MessageAgent):
    display_name = "Course Agent"
    participant = "A1"

    async def handle(self, sender, message_id, action, data):
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        if action == "rank":
            session_id = data["session_id"]
            courses = self.database.query(
                """SELECT c.lecturer_id, c.cohort_id, c.target_year FROM sessions s JOIN courses c ON c.id = s.course_id
                   WHERE s.id = ?""",
                (session_id,),
            )
            if not courses:
                return {"error": "COURSE_CHANGED"}
            course = courses[0]
            assign_missing = data.get("assign_missing", False)
            approved_cohorts = data.get("approved_cohorts", [])
            if course["lecturer_id"] is None and not assign_missing:
                return {"error": "LECTURER_ASSIGNMENT_REQUIRED"}
            if course["cohort_id"] is None:
                target_year = course["target_year"]
                if not approved_cohorts and (target_year is None or not assign_missing):
                    return {"error": "COHORT_APPROVAL_REQUIRED"}
                with self.database.transaction(write=False) as db:
                    term = current_term(db)
                    approved_cohorts = [
                        row["id"] for row in db.execute("SELECT id, name FROM cohorts")
                        if (not approved_cohorts or row["id"] in approved_cohorts)
                        and can_assign_cohort(row["name"], term)
                        and (target_year is None or cohort_study_year(row["name"], term) == target_year)
                    ]
                if not approved_cohorts:
                    year = f" Year {target_year}" if target_year is not None else ""
                    return {"error": f"No eligible{year} cohort for {term}"}
            options = self.database.query(CANDIDATES_SQL, (assign_missing, json.dumps(approved_cohorts), session_id))
            if not options and not self.database.query(
                f"SELECT 1 {AVAILABLE_LECTURER_SLOTS} WHERE s0.id = ? LIMIT 1", (assign_missing, session_id)
            ):
                return {"error": "LECTURER_AVAILABILITY_REQUIRED"}
            return {"candidates": [dict(row) for row in options]}
        if action == "propose":
            self.database.execute(
                "INSERT INTO audit_events (id, transaction_id, actor, event) VALUES (?, ?, ?, 'PROPOSE')",
                (str(uuid4()), data["transaction_id"], self.participant),
            )

            async def offer(peer):
                try:
                    return await self.request(peer, "hold", data)
                except TimeoutError:
                    return {"error": "REPLY_TIMEOUT"}

            return {"offers": await asyncio.gather(offer("lecturer@localhost"), offer("room@localhost"))}
        return {"error": "INVALID_ACTION"}
