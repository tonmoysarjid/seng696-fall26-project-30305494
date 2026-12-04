import asyncio
from collections import defaultdict
from uuid import uuid4

from agents.messaging import MessageAgent
from services.cohorts import can_assign_cohort, cohort_study_year, current_term


class CourseAgent(MessageAgent):
    display_name = "Course Agent"
    participant = "A1"

    async def handle(self, sender, message_id, action, data):
        if sender != "coordinator@localhost":
            return {"error": "UNAUTHORIZED_SENDER"}
        if action == "rank":
            return await self.rank(data)
        if action == "propose":
            self.database.execute(
                "INSERT INTO audit_events (id, transaction_id, actor, event) VALUES (?, ?, ?, 'PROPOSE')",
                (str(uuid4()), data["transaction_id"], self.participant),
            )
            return {"offers": await asyncio.gather(
                self.consult("lecturer@localhost", "hold", data),
                self.consult("room@localhost", "hold", data),
            )}
        return {"error": "INVALID_ACTION"}

    async def consult(self, peer, action, data):
        try:
            return await self.request(peer, action, data)
        except TimeoutError:
            return {"error": "REPLY_TIMEOUT"}

    async def rank(self, data):
        session_id = data["session_id"]
        assign_missing = data.get("assign_missing", False)
        approved_cohorts = data.get("approved_cohorts", [])
        with self.database.transaction(write=False) as db:
            course = db.execute(
                """SELECT c.id, c.lecturer_id, c.cohort_id, c.target_year
                   FROM sessions s JOIN courses c ON c.id = s.course_id WHERE s.id = ?""",
                (session_id,),
            ).fetchone()
            if course is None:
                return {"error": "COURSE_CHANGED"}
            if course["lecturer_id"] is None and not assign_missing:
                return {"error": "LECTURER_ASSIGNMENT_REQUIRED"}

            if course["cohort_id"] is not None:
                cohort_loads = {course["cohort_id"]: 0}
            else:
                target_year = course["target_year"]
                if not approved_cohorts and (target_year is None or not assign_missing):
                    return {"error": "COHORT_APPROVAL_REQUIRED"}
                term = current_term(db)
                cohort_loads = {
                    row["id"]: row["course_count"] for row in db.execute(
                        """SELECT g.id, g.name, count(c.id) AS course_count
                           FROM cohorts g LEFT JOIN courses c ON c.cohort_id = g.id GROUP BY g.id"""
                    )
                    if (not approved_cohorts or row["id"] in approved_cohorts)
                    and can_assign_cohort(row["name"], term)
                    and (target_year is None or cohort_study_year(row["name"], term) == target_year)
                }
                if not cohort_loads:
                    year = f" Year {target_year}" if target_year is not None else ""
                    return {"error": f"No eligible{year} cohort for {term}"}

            preferences = {
                row["slot_id"]: row["preference"] for row in db.execute(
                    "SELECT slot_id, preference FROM course_preferences WHERE course_id = ?", (course["id"],)
                )
            }
            cohort_holds = {
                (row["cohort_id"], row["slot_id"]) for row in db.execute(
                    "SELECT cohort_id, slot_id FROM group_reservations WHERE state IN ('HELD', 'PREPARED', 'COMMITTED')"
                )
                if row["cohort_id"] in cohort_loads
            }

        lecturers, rooms = await asyncio.gather(
            self.consult("lecturer@localhost", "lecturer_options", {
                "session_id": session_id, "assign_missing": assign_missing,
            }),
            self.consult("room@localhost", "room_options", {
                "session_id": session_id, "excluded_room": data.get("excluded_room"),
            }),
        )
        error = lecturers.get("error") or rooms.get("error")
        if error:
            return {"error": error}
        if not lecturers["has_availability"]:
            return {"error": "LECTURER_AVAILABILITY_REQUIRED"}
        candidates = self.rank_options(
            lecturers["options"], rooms["options"], cohort_loads, cohort_holds, preferences,
        )
        return {"candidates": candidates}

    @staticmethod
    def rank_options(lecturers, rooms, cohort_loads, cohort_holds, preferences):
        rooms_by_slot = defaultdict(list)
        for room in rooms:
            rooms_by_slot[room["slot_id"]].append(room)

        ranked = []
        for lecturer in lecturers:
            slot = lecturer["slot_id"]
            preference = lecturer["lecturer_preference"] + preferences.get(slot, 1)
            for cohort, cohort_load in cohort_loads.items():
                if (cohort, slot) in cohort_holds:
                    continue
                for room in rooms_by_slot[slot]:
                    order = (
                        lecturer["lecturer_load"], cohort_load, -preference, room["spare_capacity"],
                        lecturer["weekday"], lecturer["start_minute"], room["room_id"], lecturer["lecturer_id"], cohort,
                    )
                    candidate = {
                        "slot_id": slot, "cohort_id": cohort,
                        "lecturer_id": lecturer["lecturer_id"], "lecturer_version": lecturer["lecturer_version"],
                        "room_id": room["room_id"], "room_version": room["room_version"],
                    }
                    ranked.append((order, candidate))
        ranked.sort(key=lambda proposal: proposal[0])
        return [candidate for _, candidate in ranked]
