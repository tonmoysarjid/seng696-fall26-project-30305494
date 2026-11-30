from agents.resource import ResourceAgent


class LecturerAgent(ResourceAgent):
    display_name = "Lecturer Agent"
    participant = "A2"
    resource_key = "lecturer_id"
    version_key = "lecturer_version"
    busy_reason = "LECTURER_BUSY"

    async def handle(self, sender, message_id, action, data):
        if action not in ("withdraw", "set_availability"):
            return await super().handle(sender, message_id, action, data)
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        with self.database.transaction() as db:
            if action == "withdraw":
                changed = self.apply_availability(db, data["lecturer_id"], [(data["slot_id"], 0)])
                return {"withdrawn": True} if changed else {"error": "LECTURER_SLOT_ALREADY_UNAVAILABLE"}
            lecturer = db.execute(
                """SELECT l.id FROM lecturers l JOIN users u ON u.id = l.user_id
                   WHERE u.email = ? AND u.role = 'LECTURER' AND u.active = 1""",
                (data["email"],),
            ).fetchone()
            if lecturer is None:
                return {"error": "LECTURER_ACCOUNT_UNAVAILABLE"}
            lecturer_id = lecturer["id"]
            slots = {
                row["slot_id"] for row in db.execute(
                    """SELECT a.slot_id FROM lecturer_availability a JOIN slots s ON s.id = a.slot_id
                       WHERE a.lecturer_id = ? AND s.enabled = 1""",
                    (lecturer_id,),
                )
            }
            changes = [(slot, 0) for slot in data["blocked"]] + [(slot, 1) for slot in data["restored"]]
            if any(slot not in slots for slot, _ in changes):
                return {"error": "TIME_SLOT_UNAVAILABLE"}
            self.apply_availability(db, lecturer_id, changes)
            return {"saved": True}

    @staticmethod
    def apply_availability(db, lecturer_id, changes):
        changed = db.executemany(
            """UPDATE lecturer_availability SET allowed = ?, version = version + 1
               WHERE lecturer_id = ? AND slot_id = ? AND allowed <> ?""",
            ((allowed, lecturer_id, slot, allowed) for slot, allowed in changes),
        ).rowcount
        if changed:
            db.execute("UPDATE lecturers SET version = version + 1 WHERE id = ?", (lecturer_id,))
        return changed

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
