from agents.resource import ResourceAgent


class RoomAgent(ResourceAgent):
    display_name = "Room Agent"
    participant = "A3"
    resource_key = "room_id"
    version_key = "room_version"
    busy_reason = "ROOM_BUSY"

    async def handle(self, sender, message_id, action, data):
        if action == "room_options":
            if sender != "course@localhost":
                return {"error": "UNAUTHORIZED_SENDER"}
            session_id = data["session_id"]
            excluded_room = data.get("excluded_room")
            options = self.room_options(session_id, excluded_room=excluded_room)
            if not options and self.database.query(
                """SELECT 1 FROM sessions s JOIN courses c ON c.id = s.course_id
                   WHERE s.id = ? AND c.enrolment > (
                       SELECT max(capacity) FROM rooms WHERE operational = 1 AND id IS NOT ?
                   )""",
                (session_id, excluded_room),
            ):
                return {"error": "NO_ALTERNATIVE_ROOM_WITH_CAPACITY" if excluded_room else "NO_ROOM_WITH_CAPACITY"}
            return {"options": options}
        if action not in ("close", "free_room"):
            return await super().handle(sender, message_id, action, data)
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        room_id = data["room_id"]
        if action == "free_room":
            with self.database.transaction(write=False) as db:
                room = db.execute("SELECT name FROM rooms WHERE id = ? AND operational = 1", (room_id,)).fetchone()
                if room is None:
                    return {"error": "Choose an open room to free up."}
                bookings = db.execute(
                    "SELECT id FROM assignments WHERE room_id = ? AND state IN ('PUBLISHED', 'COMMITTED')",
                    (room_id,),
                ).fetchall()
                return {"room": room["name"], "bookings": [booking["id"] for booking in bookings]}
        with self.database.transaction() as db:
            room = db.execute("SELECT operational FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if room is None:
                return {"error": "UNKNOWN_ROOM"}
            if room["operational"]:
                db.execute("UPDATE rooms SET operational = 0, version = version + 1 WHERE id = ?", (room_id,))
        return {"closed": True}

    def room_options(self, session_id, *, excluded_room=None):
        rows = self.database.query(
            """SELECT s.id AS slot_id, r.id AS room_id, r.version AS room_version,
                      r.capacity - c.enrolment AS spare_capacity
               FROM sessions se JOIN courses c ON c.id = se.course_id
               JOIN rooms r ON r.operational = 1 AND r.capacity >= c.enrolment
               JOIN slots s ON s.enabled = 1
               WHERE se.id = ? AND r.id IS NOT ?
                 AND NOT EXISTS (
                     SELECT 1 FROM room_unavailability u WHERE u.room_id = r.id AND u.slot_id = s.id
                 )
                 AND NOT EXISTS (
                     SELECT equipment_name FROM course_equipment WHERE course_id = c.id
                     EXCEPT SELECT equipment_name FROM room_equipment WHERE room_id = r.id
                 )
                 AND NOT EXISTS (
                     SELECT 1 FROM resource_holds h WHERE h.room_id = r.id AND h.slot_id = s.id
                       AND (h.state IN ('PREPARED', 'COMMITTED')
                            OR (h.state = 'HELD' AND julianday(h.expires_at) > julianday('now')))
                 )""",
            (session_id, excluded_room),
        )
        return [dict(row) for row in rows]

    def validate(self, db, session_id, candidate):
        room = db.execute(
            """SELECT r.*, c.enrolment, EXISTS (
                   SELECT 1 FROM room_unavailability WHERE room_id = r.id AND slot_id = ?
               ) AS unavailable
               FROM rooms r JOIN sessions s ON s.id = ?
               JOIN courses c ON c.id = s.course_id WHERE r.id = ?""",
            (candidate["slot_id"], session_id, candidate["room_id"]),
        ).fetchone()
        if not room or not room["operational"] or room["unavailable"]:
            return "ROOM_UNAVAILABLE"
        if room["version"] != candidate["room_version"]:
            return "VERSION_MISMATCH"
        if room["capacity"] < room["enrolment"]:
            return "ROOM_CAPACITY"
        missing = db.execute(
            """SELECT e.equipment_name
               FROM sessions s JOIN course_equipment e ON e.course_id = s.course_id WHERE s.id = ?
               EXCEPT SELECT equipment_name FROM room_equipment WHERE room_id = ?""",
            (session_id, candidate["room_id"]),
        ).fetchone()
        return "ROOM_EQUIPMENT" if missing else None
