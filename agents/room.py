from agents.resource import ResourceAgent


class RoomAgent(ResourceAgent):
    display_name = "Room Agent"
    participant = "A3"
    resource_key = "room_id"
    version_key = "room_version"
    busy_reason = "ROOM_BUSY"

    async def handle(self, sender, message_id, action, data):
        if action != "close":
            return await super().handle(sender, message_id, action, data)
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        room_id = data["room_id"]
        with self.database.transaction() as db:
            room = db.execute("SELECT operational FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if room is None:
                return {"error": "UNKNOWN_ROOM"}
            if room["operational"]:
                db.execute("UPDATE rooms SET operational = 0, version = version + 1 WHERE id = ?", (room_id,))
        return {"closed": True}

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
