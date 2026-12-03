from agents.resource import ResourceAgent


class LecturerAgent(ResourceAgent):
    display_name = "Lecturer Agent"
    participant = "A2"
    resource_key = "lecturer_id"
    version_key = "lecturer_version"
    busy_reason = "LECTURER_BUSY"

    async def handle(self, sender, message_id, action, data):
        if action == "lecturer_options":
            if sender != "course@localhost":
                return {"error": "UNAUTHORIZED_SENDER"}
            return self.lecturer_options(data["session_id"], data.get("assign_missing", False))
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
                   WHERE (l.id = ? OR u.email = ?) AND u.role = 'LECTURER' AND u.active = 1""",
                (data.get("lecturer_id"), data.get("email")),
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
            before, after = set(data["before"]), set(data["after"])
            changes = [(slot, 0) for slot in sorted(before - after)] + [
                (slot, 1) for slot in sorted(after - before)
            ]
            if any(slot not in slots for slot, _ in changes):
                return {"error": "TIME_SLOT_UNAVAILABLE"}
            return {"saved": bool(self.apply_availability(db, lecturer_id, changes))}

    def lecturer_options(self, session_id, assign_missing):
        rows = self.database.query(
            """SELECT ts.id AS slot_id, l.id AS lecturer_id, l.version AS lecturer_version,
                      a.preference AS lecturer_preference, ts.weekday, ts.start_minute,
                      CASE WHEN c.lecturer_id IS NULL THEN
                          (SELECT count(*) FROM courses WHERE lecturer_id = l.id)
                      ELSE 0 END AS lecturer_load,
                      EXISTS (
                          SELECT 1 FROM resource_holds h
                          WHERE h.slot_id = ts.id AND h.lecturer_id = l.id
                            AND (h.state IN ('PREPARED', 'COMMITTED')
                                 OR (h.state = 'HELD' AND julianday(h.expires_at) > julianday('now')))
                      ) AS busy
               FROM sessions s JOIN courses c ON c.id = s.course_id
               JOIN lecturers l ON (l.id = c.lecturer_id OR (c.lecturer_id IS NULL AND ?))
               JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER' AND u.active = 1
               JOIN lecturer_availability a ON a.lecturer_id = l.id AND a.allowed = 1
               JOIN slots ts ON ts.id = a.slot_id AND ts.enabled = 1
               WHERE s.id = ?""",
            (assign_missing, session_id),
        )
        options = []
        for row in rows:
            if not row["busy"]:
                option = dict(row)
                del option["busy"]
                options.append(option)
        return {"options": options, "has_availability": bool(rows)}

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
            JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER' AND u.active = 1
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
