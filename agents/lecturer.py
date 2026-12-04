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
        if action not in ("withdraw", "set_availability", "validate_assignment", "balance_load"):
            return await super().handle(sender, message_id, action, data)
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        if action == "balance_load":
            return {"transfers": self.balance_load()}
        if action == "validate_assignment":
            lecturer = self.database.query(
                """SELECT l.name FROM lecturers l JOIN users u ON u.id = l.user_id
                   WHERE l.id = ? AND u.role = 'LECTURER' AND u.active = 1""",
                (data["lecturer_id"],),
            )
            if not lecturer:
                return {"error": "Choose an active lecturer account."}
            return {"lecturer": lecturer[0]["name"]}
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
            if data.get("clear"):
                slots = db.execute(
                    """SELECT a.slot_id FROM lecturer_availability a JOIN slots s ON s.id = a.slot_id
                       WHERE a.lecturer_id = ? AND a.allowed = 1 AND s.enabled = 1""",
                    (lecturer_id,),
                ).fetchall()
                return {"saved": bool(self.apply_availability(db, lecturer_id, [(row["slot_id"], 0) for row in slots]))}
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

    def balance_load(self):
        with self.database.transaction(write=False) as db:
            loads = {
                row["id"]: row["course_count"] for row in db.execute(
                    """SELECT l.id, count(c.id) AS course_count
                       FROM lecturers l JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER' AND u.active = 1
                       LEFT JOIN courses c ON c.lecturer_id = l.id AND c.deleted_at IS NULL
                       GROUP BY l.id ORDER BY l.id"""
                )
            }
            available = {
                (row["lecturer_id"], row["slot_id"]) for row in db.execute(
                    """SELECT a.lecturer_id, a.slot_id FROM lecturer_availability a
                       JOIN slots s ON s.id = a.slot_id AND s.enabled = 1 WHERE a.allowed = 1"""
                )
            }
            busy = {
                (row["lecturer_id"], row["slot_id"]) for row in db.execute(
                    """SELECT lecturer_id, slot_id FROM resource_holds WHERE lecturer_id IS NOT NULL
                       AND (state IN ('PREPARED', 'COMMITTED')
                            OR (state = 'HELD' AND julianday(expires_at) > julianday('now')))"""
                )
            }
            courses = [
                dict(row) for row in db.execute(
                    """SELECT c.id AS course_id, a.session_id, a.lecturer_id, a.slot_id, a.room_id
                       FROM assignments a JOIN sessions s ON s.id = a.session_id
                       JOIN courses c ON c.id = s.course_id AND c.lecturer_id = a.lecturer_id
                       JOIN slots ts ON ts.id = a.slot_id AND ts.enabled = 1
                       JOIN rooms r ON r.id = a.room_id AND r.operational = 1 AND r.capacity >= c.enrolment
                       WHERE a.state = 'PUBLISHED' AND c.deleted_at IS NULL
                       ORDER BY c.id"""
                ) if row["lecturer_id"] in loads
            ]
        transfers = []
        while courses:
            choices = (
                (loads[lecturer_id] - loads[course["lecturer_id"]], loads[lecturer_id],
                 course["course_id"], lecturer_id, index)
                for index, course in enumerate(courses) for lecturer_id in loads
                if loads[course["lecturer_id"]] - loads[lecturer_id] >= 2
                and (lecturer_id, course["slot_id"]) in available
                and (lecturer_id, course["slot_id"]) not in busy
            )
            choice = min(choices, default=None)
            if choice is None:
                break
            _, _, _, lecturer_id, index = choice
            course = courses.pop(index)
            previous = course["lecturer_id"]
            slot_id = course["slot_id"]
            busy.discard((previous, slot_id))
            busy.add((lecturer_id, slot_id))
            loads[previous] -= 1
            loads[lecturer_id] += 1
            transfers.append({**course, "lecturer_id": lecturer_id})
        return transfers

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
