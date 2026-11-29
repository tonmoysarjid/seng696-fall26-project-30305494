import asyncio
from uuid import uuid4

from agents.messaging import MessageAgent

CANDIDATES_SQL = """
SELECT s.id AS slot_id, r.id AS room_id, c.lecturer_id, c.cohort_id,
       r.version AS room_version, l.version AS lecturer_version
FROM sessions s0 JOIN courses c ON c.id = s0.course_id
JOIN lecturers l ON l.id = c.lecturer_id
JOIN lecturer_availability a ON a.lecturer_id = l.id AND a.allowed = 1
JOIN slots s ON s.id = a.slot_id AND s.enabled = 1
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
ORDER BY a.preference + coalesce(p.preference, 1) DESC,
         r.capacity - c.enrolment, s.weekday, s.start_minute, r.id
"""


class CourseAgent(MessageAgent):
    display_name = "Course Agent"
    participant = "A1"

    async def handle(self, sender, message_id, action, data):
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        if action == "rank":
            return {"candidates": [dict(row) for row in self.database.query(CANDIDATES_SQL, (data["session_id"],))]}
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
