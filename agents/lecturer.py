from agents.resource import ResourceAgent


class LecturerAgent(ResourceAgent):
    display_name = "Lecturer Agent"
    participant = "A2"
    resource_key = "lecturer_id"
    version_key = "lecturer_version"
    busy_reason = "LECTURER_BUSY"

    async def handle(self, sender, message_id, action, data):
        if action != "withdraw":
            return await super().handle(sender, message_id, action, data)
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        with self.database.transaction() as db:
            changed = db.execute(
                """UPDATE lecturer_availability SET allowed = 0, version = version + 1
                   WHERE lecturer_id = ? AND slot_id = ? AND allowed = 1""",
                (data["lecturer_id"], data["slot_id"]),
            ).rowcount
            if not changed:
                return {"error": "LECTURER_SLOT_ALREADY_UNAVAILABLE"}
            db.execute("UPDATE lecturers SET version = version + 1 WHERE id = ?", (data["lecturer_id"],))
        return {"withdrawn": True}

    def validate(self, db, session_id, candidate):
        lecturer = db.execute(
            """
            SELECT l.id, l.version, a.allowed FROM sessions s
            JOIN courses c ON c.id = s.course_id
            JOIN lecturers l ON l.id = ? AND (c.lecturer_id IS NULL OR c.lecturer_id = l.id)
            JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER'
                        AND (c.lecturer_id IS NOT NULL OR u.active = 1)
            LEFT JOIN lecturer_availability a ON a.lecturer_id = l.id AND a.slot_id = ?
            WHERE s.id = ?
            """,
            (candidate["lecturer_id"], candidate["slot_id"], session_id),
        ).fetchone()
        if not lecturer or lecturer["id"] != candidate["lecturer_id"]:
            return "INVALID_LECTURER"
        if lecturer["version"] != candidate["lecturer_version"]:
            return "VERSION_MISMATCH"
        if not lecturer["allowed"]:
            return "LECTURER_UNAVAILABLE"
        return None
