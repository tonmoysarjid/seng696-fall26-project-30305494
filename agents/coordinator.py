import asyncio
import json
import sqlite3
from uuid import uuid4

from agents.messaging import MessageAgent
from services.cohorts import can_assign_cohort, cohort_study_year, current_term
from services.timetable import published_sessions

COURSE = "course@localhost"
RESOURCES = ("lecturer@localhost", "room@localhost")
COURSE_REPLY_TIMEOUT = 6


class CoordinatorAgent(MessageAgent):
    display_name = "Timetable Coordinator"
    participant = "A4"

    def __init__(self, jid, password, database):
        super().__init__(jid, password, database)
        self.scheduling = asyncio.Lock()
        self.workflow = {
            "run_id": "", "epoch_id": None, "stage": "idle", "trigger": "", "course": "",
            "checked": 0, "total": 0, "published": 0, "unresolved": 0,
            "message": "Waiting for a timetable change.",
        }

    def restore_workflow(self):
        previous = self.database.query(
            """SELECT e.id, e.source,
                      (SELECT count(*) FROM assignments a WHERE a.epoch_id = e.id AND a.publication_version IS NOT NULL)
                          AS published,
                      (SELECT count(*) FROM unresolved_requests u WHERE u.epoch_id = e.id) AS unresolved
               FROM scheduling_epochs e WHERE e.completed = 1 ORDER BY e.id DESC LIMIT 1"""
        )
        if previous:
            run = previous[0]
            checked = run["published"] + run["unresolved"]
            self.workflow.update(
                run_id=str(run["id"]), epoch_id=run["id"], stage="complete", trigger=run["source"], checked=checked,
                total=checked, published=run["published"], unresolved=run["unresolved"],
                message="Latest completed scheduling run.",
            )

    async def handle(self, sender, message_id, action, data):
        return {"error": "INVALID_ACTION"}

    async def call(self, peer, action, data, **options):
        try:
            return await self.request(peer, action, data, **options)
        except TimeoutError:
            return {"error": "REPLY_TIMEOUT"}

    async def schedule(
        self, close_room=None, withdraw=None, lecturer_assignment=None, slot_change=None,
        configuration_change=None, *, availability=None, free_room=None, balance_load=False, assign_missing=False,
        approved_cohorts=(), trigger=None,
    ):
        async with self.scheduling:
            repairs = (close_room, withdraw, lecturer_assignment, slot_change, configuration_change, availability)
            action = "repair" if balance_load or free_room is not None or any(option is not None for option in repairs) else "schedule"
            self.workflow.update(
                run_id=str(uuid4()), epoch_id=None, stage="applying", trigger=trigger or "Manual scheduling run", course="",
                checked=0, total=0, published=0, unresolved=0,
                message="The Coordinator is checking the latest timetable changes.",
            )
            with self.track_activity(action):
                try:
                    error = await self.run_schedule(
                        *repairs, free_room=free_room, balance_load=balance_load,
                        assign_missing=assign_missing, approved_cohorts=approved_cohorts,
                    )
                except (Exception, asyncio.CancelledError):
                    self.workflow.update(stage="error", course="", message="Scheduling was interrupted.")
                    raise
            if error == "AVAILABILITY_UNCHANGED":
                self.workflow.update(stage="complete", course="", message="Lecturer availability was already up to date.")
            elif error:
                self.workflow.update(stage="error", course="", message="The timetable change could not be applied.")
            else:
                waiting = self.workflow["checked"] - self.workflow["published"] - self.workflow["unresolved"]
                message = (
                    f"{waiting} confirmed {'class awaits' if waiting == 1 else 'classes await'} final publication."
                    if waiting else "Scheduling finished. Valid published classes were kept."
                )
                self.workflow.update(stage="complete", course="", message=message)
            return error

    async def auto_schedule(self, trigger, **changes):
        return await self.schedule(
            **changes, assign_missing=True, approved_cohorts=None, trigger=trigger,
        )

    def automation_cohorts(self):
        return [row["cohort_id"] for row in self.database.query("SELECT cohort_id FROM automation_cohorts")]

    async def save_automation_cohorts(self, cohort_ids):
        def save(db):
            term = current_term(db)
            eligible = {
                row["id"] for row in db.execute("SELECT id, name FROM cohorts")
                if can_assign_cohort(row["name"], term)
            }
            selected = set(cohort_ids)
            if not selected <= eligible:
                return "Choose cohorts eligible for the current term."
            db.execute("DELETE FROM automation_cohorts")
            db.executemany("INSERT INTO automation_cohorts (cohort_id) VALUES (?)", [(key,) for key in sorted(selected)])
            return None

        return await self.auto_schedule("Automatic cohort policy saved", configuration_change=save)

    async def resolve_course_cohort(self, session_id, epoch_id, cohort_id):
        def assign(db):
            course = db.execute(
                """SELECT c.id, c.name, c.target_year
                   FROM sessions s JOIN courses c ON c.id = s.course_id
                   JOIN unresolved_requests u ON u.session_id = s.id
                   WHERE s.id = ? AND s.state = 'UNRESOLVED' AND c.cohort_id IS NULL AND c.deleted_at IS NULL
                     AND u.epoch_id = ? AND u.epoch_id = (
                         SELECT max(epoch_id) FROM unresolved_requests WHERE session_id = s.id
                     )
                     AND EXISTS (SELECT 1 FROM json_each(u.reasons) WHERE value = 'COHORT_APPROVAL_REQUIRED')""",
                (session_id, epoch_id),
            ).fetchone()
            if course is None:
                return "This decision has changed. Refresh scheduling to see the current options."
            cohort = db.execute("SELECT name FROM cohorts WHERE id = ?", (cohort_id,)).fetchone()
            term = current_term(db)
            if cohort is None or not can_assign_cohort(cohort["name"], term) or (
                course["target_year"] is not None and cohort_study_year(cohort["name"], term) != course["target_year"]
            ):
                return "Choose a cohort eligible for this course in the current term."
            db.execute(
                "UPDATE courses SET cohort_id = ?, version = version + 1 WHERE id = ?",
                (cohort_id, course["id"]),
            )
            self.workflow["trigger"] = f"{cohort['name']} assigned to {course['name']}"
            return None

        return await self.auto_schedule("Course cohort decision submitted", configuration_change=assign)

    async def run_schedule(
        self, close_room, withdraw, lecturer_assignment, slot_change, configuration_change, availability,
        *, free_room=None, balance_load=False, assign_missing, approved_cohorts,
    ):
        await self.recover()
        with self.database.transaction(write=False) as db:
            before = published_sessions(db)
        transfers = {}
        if balance_load:
            response = await self.call(RESOURCES[0], "balance_load", {}, timeout=COURSE_REPLY_TIMEOUT)
            if response.get("error"):
                return response["error"]
            transfers = {transfer["session_id"]: transfer for transfer in response["transfers"]}
        if close_room is not None:
            room = self.database.query("SELECT name FROM rooms WHERE id = ?", (close_room,))
            if room:
                self.workflow["trigger"] = f"{room[0]['name']} closed"
            response = await self.call(RESOURCES[1], "close", {"room_id": close_room})
            if response.get("error"):
                return response["error"]
        released_room_bookings = ()
        if free_room is not None:
            response = await self.call(RESOURCES[1], "free_room", {"room_id": free_room})
            if response.get("error"):
                return response["error"]
            released_room_bookings = response["bookings"]
            self.workflow["trigger"] = f"{response['room']} freed up"
        if lecturer_assignment is not None:
            response = await self.call(RESOURCES[0], "validate_assignment", {"lecturer_id": lecturer_assignment[1]})
            if response.get("error"):
                return response["error"]
        if withdraw is not None:
            response = await self.call(RESOURCES[0], "withdraw", withdraw)
            if response.get("error"):
                return response["error"]
        if availability is not None:
            response = await self.call(RESOURCES[0], "set_availability", availability)
            if response.get("error"):
                return response["error"]
            if response.get("saved") is False:
                return "AVAILABILITY_UNCHANGED"
        with self.database.transaction() as db:
            if transfers:
                db.executemany(
                    "UPDATE courses SET lecturer_id = ?, version = version + 1 WHERE id = ?",
                    [(item["lecturer_id"], item["course_id"]) for item in transfers.values()],
                )
            if configuration_change is not None:
                error = configuration_change(db)
                if error:
                    return error
            if slot_change is not None:
                error = slot_change.apply(db)
                if error:
                    return error
            if lecturer_assignment is not None:
                error = self.assign_lecturer(db, *lecturer_assignment)
                if error:
                    return error
            if approved_cohorts is None:
                approved_cohorts = [row["cohort_id"] for row in db.execute("SELECT cohort_id FROM automation_cohorts")]
            epoch = db.execute(
                "INSERT INTO scheduling_epochs (source, completed) VALUES (?, 0)", (self.workflow["trigger"],)
            ).lastrowid
            session_scope = json.dumps(list(transfers)) if balance_load else None
            affected = self.invalidate_disruptions(
                db, epoch, released_room_bookings=released_room_bookings, session_scope=session_scope,
            )
            sessions = db.execute(
                """SELECT s.id, c.name FROM sessions s JOIN courses c ON c.id = s.course_id
                   WHERE c.deleted_at IS NULL AND NOT EXISTS (
                       SELECT 1 FROM assignments a WHERE a.session_id = s.id
                         AND a.state IN ('COMMITTED', 'PUBLISHED')
                   )
                   AND (? IS NULL OR s.id IN (SELECT value FROM json_each(?)))
                   ORDER BY s.course_id""",
                (session_scope, session_scope),
            ).fetchall()

        for transaction_id in affected:
            await self.deliver_decision(transaction_id)
        self.workflow.update(
            epoch_id=epoch, stage="ranking", total=len(sessions),
            message="The Lecturer and Room agents find options. The Course Agent matches them to cohorts.",
        )
        rank_options = {"assign_missing": assign_missing, "approved_cohorts": approved_cohorts, "excluded_room": free_room}
        ranked = []
        for session in sessions:
            self.workflow["course"] = session["name"]
            reply = await self.call(
                COURSE, "rank", {"session_id": session["id"], **rank_options}, timeout=COURSE_REPLY_TIMEOUT
            )
            ranked.append((session, reply))
        ranked.sort(key=lambda entry: len(entry[1].get("candidates", [])))
        self.workflow.update(
            stage="reserving",
            message="The Coordinator checks cohort conflicts and publishes confirmed reservations.",
        )
        for session, reply in ranked:
            session_id = session["id"]
            self.workflow["course"] = session["name"]
            # Re-rank against holds committed for earlier sessions.
            if reply.get("candidates"):
                reply = await self.call(
                    COURSE, "rank", {"session_id": session_id, **rank_options}, timeout=COURSE_REPLY_TIMEOUT
                )
            if session_id in transfers and reply.get("candidates"):
                transfer = transfers[session_id]
                reply["candidates"].sort(key=lambda candidate: (
                    candidate["slot_id"] != transfer["slot_id"], candidate["room_id"] != transfer["room_id"],
                ))
            outcome = await self.schedule_session(epoch, session_id, reply)
            self.workflow["checked"] += 1
            if outcome in ("published", "unresolved"):
                self.workflow[outcome] += 1
        with self.database.transaction() as db:
            after = published_sessions(db)
            changes = [
                {"before": before.get(session), "after": after.get(session)}
                for session in dict.fromkeys((*before, *after))
                if before.get(session) != after.get(session)
            ]
            db.execute(
                "UPDATE scheduling_epochs SET completed = 1, timetable_changes = ? WHERE id = ?",
                (json.dumps(changes), epoch),
            )
        return None

    @staticmethod
    def assign_lecturer(db, course_id, lecturer_id):
        course = db.execute(
            "SELECT lecturer_id FROM courses WHERE id = ? AND deleted_at IS NULL", (course_id,)
        ).fetchone()
        if course is None:
            return "Choose an existing course."
        lecturer = db.execute(
            """SELECT l.id FROM lecturers l JOIN users u ON u.id = l.user_id
               WHERE l.id = ? AND u.role = 'LECTURER' AND u.active = 1""",
            (lecturer_id,),
        ).fetchone()
        if lecturer is None:
            return "Choose an active lecturer account."
        if course["lecturer_id"] != lecturer_id:
            db.execute(
                "UPDATE courses SET lecturer_id = ?, version = version + 1 WHERE id = ?", (lecturer_id, course_id)
            )
        return None

    async def schedule_session(self, epoch, session_id, reply):
        reasons = []
        attempts = 0
        cohort_conflicts = set()
        for candidate in reply.get("candidates", []):
            cohort_slot = (candidate["cohort_id"], candidate["slot_id"])
            if cohort_slot in cohort_conflicts:
                continue
            if attempts == 3:
                break
            attempts += 1
            transaction_id = str(uuid4())
            self.database.execute(
                """INSERT INTO scheduling_transactions (id, session_id, epoch_id, round, candidate)
                   VALUES (?, ?, ?, ?, ?)""",
                (transaction_id, session_id, epoch, attempts, json.dumps(candidate)),
            )
            payload = {"transaction_id": transaction_id}
            proposed = await self.call(COURSE, "propose", payload, timeout=COURSE_REPLY_TIMEOUT)
            offers = proposed.get("offers", [])
            error = proposed.get("error")
            if not error:
                error = next((offer["error"] for offer in offers if "error" in offer), None)
                if not error and (len(offers) != 2 or any(not offer.get("hold_id") for offer in offers)):
                    error = "INCOMPLETE_OFFERS"
            if not error:
                error = self.reserve_group(transaction_id, session_id, candidate)
            if not error:
                prepared = await asyncio.gather(*(
                    self.call(peer, "prepare", {**payload, "hold_id": offer["hold_id"]})
                    for peer, offer in zip(RESOURCES, offers, strict=True)
                ))
                error = next((item["error"] for item in prepared if "error" in item), None)

            error = self.record_decision(transaction_id, error)
            published = await self.deliver_decision(transaction_id)
            if not error:
                return "published" if published else "committed"
            reasons.append(error)
            if error == "COHORT_BUSY":
                cohort_conflicts.add(cohort_slot)

        if not reasons:
            reasons.append(reply.get("error", "NO_FEASIBLE_CANDIDATE"))
        with self.database.transaction() as db:
            db.execute(
                "INSERT INTO unresolved_requests (epoch_id, session_id, attempt_count, reasons) VALUES (?, ?, ?, ?)",
                (epoch, session_id, attempts, json.dumps(reasons)),
            )
            db.execute("UPDATE sessions SET state = 'UNRESOLVED' WHERE id = ?", (session_id,))
        return "unresolved"

    def reserve_group(self, transaction_id, session_id, candidate):
        try:
            changed = self.database.execute(
                """INSERT INTO group_reservations (transaction_id, cohort_id, slot_id, state)
                   SELECT ?, ?, ?, 'PREPARED' FROM sessions s JOIN courses c ON c.id = s.course_id
                   WHERE s.id = ? AND (c.cohort_id IS NULL OR c.cohort_id = ?)
                                  AND (c.lecturer_id IS NULL OR c.lecturer_id = ?)""",
                (transaction_id, candidate["cohort_id"], candidate["slot_id"], session_id,
                 candidate["cohort_id"], candidate["lecturer_id"]),
            )
        except sqlite3.IntegrityError:
            return "COHORT_BUSY"
        return None if changed else "COURSE_CHANGED"

    def record_decision(self, transaction_id, error):
        decision_id = str(uuid4())
        with self.database.transaction() as db:
            if not error:
                error = self.confirm_course_assignments(db, transaction_id)
            outcome = "ABORT" if error else "COMMIT"
            db.execute(
                "INSERT INTO decisions (id, transaction_id, outcome, reason) VALUES (?, ?, ?, ?)",
                (decision_id, transaction_id, outcome, error),
            )
            db.execute(
                "UPDATE group_reservations SET state = ? WHERE transaction_id = ?",
                ("RELEASED" if error else "COMMITTED", transaction_id),
            )
            if not error:
                db.execute(
                    """INSERT INTO assignments
                         (id, transaction_id, session_id, epoch_id, lecturer_id, cohort_id, room_id, slot_id, decision_id)
                       SELECT ?, id, session_id, epoch_id, json_extract(candidate, '$.lecturer_id'),
                              json_extract(candidate, '$.cohort_id'), json_extract(candidate, '$.room_id'),
                              json_extract(candidate, '$.slot_id'), ?
                       FROM scheduling_transactions WHERE id = ?""",
                    (str(uuid4()), decision_id, transaction_id),
                )
            self.audit(db, transaction_id, outcome, error)
            self.enqueue(db, transaction_id, "decision")
        return error

    def confirm_course_assignments(self, db, transaction_id):
        transaction = db.execute(
            """SELECT c.id, c.lecturer_id, c.cohort_id, c.target_year, t.candidate
               FROM scheduling_transactions t JOIN sessions s ON s.id = t.session_id
               JOIN courses c ON c.id = s.course_id WHERE t.id = ?""",
            (transaction_id,),
        ).fetchone()
        candidate = json.loads(transaction["candidate"])
        lecturer_id, cohort_id = candidate["lecturer_id"], candidate["cohort_id"]
        if transaction["lecturer_id"] not in (None, lecturer_id) or transaction["cohort_id"] not in (None, cohort_id):
            return "COURSE_CHANGED"
        assignments = []
        if transaction["lecturer_id"] is None:
            lecturer = db.execute(
                """SELECT l.name FROM lecturers l JOIN users u ON u.id = l.user_id
                   WHERE l.id = ? AND u.role = 'LECTURER' AND u.active = 1""", (lecturer_id,),
            ).fetchone()
            if lecturer is None:
                return "LECTURER_ACCOUNT_UNAVAILABLE"
            assignments.append(("LECTURER_ASSIGNED", lecturer["name"]))
        if transaction["cohort_id"] is None:
            cohort = db.execute("SELECT name FROM cohorts WHERE id = ?", (cohort_id,)).fetchone()
            if cohort is None:
                return "COHORT_UNAVAILABLE"
            term = current_term(db)
            if not can_assign_cohort(cohort["name"], term):
                return "COHORT_UNAVAILABLE"
            if transaction["target_year"] is not None and cohort_study_year(cohort["name"], term) != transaction["target_year"]:
                return "COHORT_STUDY_YEAR_CHANGED"
            assignments.append(("COHORT_ASSIGNED", cohort["name"]))
        if assignments:
            db.execute(
                "UPDATE courses SET lecturer_id = ?, cohort_id = ?, version = version + 1 WHERE id = ?",
                (lecturer_id, cohort_id, transaction["id"]),
            )
            for event, name in assignments:
                self.audit(db, transaction_id, event, name)
        return None

    @staticmethod
    def enqueue(db, transaction_id, action):
        body = json.dumps({"transaction_id": transaction_id, "action": action})
        db.executemany(
            "INSERT INTO outbox (message_id, destination, body) VALUES (?, ?, ?)",
            [(str(uuid4()), peer, body) for peer in RESOURCES],
        )

    async def deliver_decision(self, transaction_id):
        messages = self.database.query(
            "SELECT * FROM outbox WHERE delivered = 0 AND json_extract(body, '$.transaction_id') = ?",
            (transaction_id,),
        )

        async def deliver(message):
            payload = json.loads(message["body"])
            action = payload.pop("action", "decision")
            response = await self.call(
                message["destination"], action, payload, message_id=message["message_id"]
            )
            if response.get("ack"):
                self.database.execute("UPDATE outbox SET delivered = 1 WHERE message_id = ?", (message["message_id"],))

        await asyncio.gather(*(deliver(message) for message in messages))
        with self.database.transaction() as db:
            assignment = db.execute(
                """SELECT a.* FROM assignments a WHERE a.transaction_id = ? AND a.state = 'COMMITTED'
                   AND (SELECT count(*) FROM decision_receipts WHERE decision_id = a.decision_id) = 2""",
                (transaction_id,),
            ).fetchone()
            if assignment:
                version = db.execute(
                    "INSERT INTO publications (epoch_id) VALUES (?)", (assignment["epoch_id"],)
                ).lastrowid
                db.execute(
                    "UPDATE assignments SET state = 'PUBLISHED', publication_version = ? WHERE id = ?",
                    (version, assignment["id"]),
                )
                db.execute("UPDATE sessions SET state = 'CONFIRMED' WHERE id = ?", (assignment["session_id"],))
                self.audit(db, transaction_id, "PUBLISHED")
            return assignment is not None

    async def recover_at_startup(self):
        self.restore_workflow()
        unfinished = self.database.query(
            "SELECT 1 FROM scheduling_epochs WHERE id = (SELECT max(id) FROM scheduling_epochs) AND completed = 0"
        )
        affected = self.database.query(
            """SELECT 1 FROM assignments a
               LEFT JOIN lecturer_availability la ON la.lecturer_id = a.lecturer_id AND la.slot_id = a.slot_id
               LEFT JOIN lecturers l ON l.id = a.lecturer_id
               LEFT JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER' AND u.active = 1
               WHERE a.state IN ('COMMITTED', 'PUBLISHED') AND (coalesce(la.allowed, 0) = 0 OR u.id IS NULL)
               LIMIT 1"""
        )
        if unfinished or affected:
            await self.auto_schedule("Published classes checked on startup")
        else:
            await self.recover()

    async def recover(self):
        abandoned = self.database.query(
            "SELECT id FROM scheduling_transactions t WHERE NOT EXISTS (SELECT 1 FROM decisions WHERE transaction_id = t.id)"
        )
        for row in abandoned:
            self.record_decision(row["id"], "RECOVERY_ABORT")
        pending = self.database.query(
            """SELECT json_extract(body, '$.transaction_id') AS id FROM outbox WHERE delivered = 0
               UNION SELECT transaction_id FROM assignments WHERE state = 'COMMITTED'"""
        )
        for row in pending:
            await self.deliver_decision(row["id"])

    def invalidate_disruptions(self, db, epoch, *, released_room_bookings=(), session_scope=None):
        affected = db.execute(
            """WITH checked AS (
               SELECT a.*, CASE WHEN c.deleted_at IS NOT NULL THEN 'COURSE_REMOVED'
                                WHEN ts.enabled = 0 THEN 'TIME_SLOT_REMOVED'
                                WHEN c.lecturer_id IS NOT a.lecturer_id THEN 'LECTURER_REASSIGNED'
                                WHEN u.id IS NULL THEN 'LECTURER_ACCOUNT_UNAVAILABLE'
                                WHEN c.cohort_id IS NOT a.cohort_id THEN 'COHORT_REASSIGNED'
                                WHEN r.operational = 0 THEN 'ROOM_CLOSED'
                                WHEN a.id IN (SELECT value FROM json_each(?)) THEN 'ROOM_FREED'
                                WHEN r.capacity < c.enrolment THEN 'ROOM_CAPACITY'
                                WHEN EXISTS (
                                    SELECT equipment_name FROM course_equipment WHERE course_id = c.id
                                    EXCEPT SELECT equipment_name FROM room_equipment WHERE room_id = r.id
                                ) THEN 'ROOM_EQUIPMENT'
                                WHEN coalesce(la.allowed, 0) = 0 THEN 'LECTURER_UNAVAILABLE'
                           END AS reason
               FROM assignments a JOIN rooms r ON r.id = a.room_id
               JOIN sessions s ON s.id = a.session_id JOIN courses c ON c.id = s.course_id
               JOIN slots ts ON ts.id = a.slot_id
               LEFT JOIN lecturers l ON l.id = a.lecturer_id
               LEFT JOIN users u ON u.id = l.user_id AND u.role = 'LECTURER' AND u.active = 1
               LEFT JOIN lecturer_availability la ON la.lecturer_id = a.lecturer_id AND la.slot_id = a.slot_id
               WHERE a.state IN ('COMMITTED', 'PUBLISHED')
                 AND (? IS NULL OR a.session_id IN (SELECT value FROM json_each(?)))
               )
               SELECT * FROM checked WHERE reason IS NOT NULL""",
            (json.dumps(released_room_bookings), session_scope, session_scope),
        ).fetchall()
        for assignment in affected:
            transaction_id = assignment["transaction_id"]
            db.execute("UPDATE assignments SET state = 'INVALIDATED' WHERE id = ?", (assignment["id"],))
            db.execute("UPDATE sessions SET state = 'PENDING' WHERE id = ?", (assignment["session_id"],))
            db.execute("UPDATE group_reservations SET state = 'RELEASED' WHERE transaction_id = ?", (transaction_id,))
            self.enqueue(db, transaction_id, "cancel")
            self.audit(db, transaction_id, "INVALIDATED", assignment["reason"])
        if affected:
            db.execute("INSERT INTO publications (epoch_id) VALUES (?)", (epoch,))
        return [assignment["transaction_id"] for assignment in affected]

    def audit(self, db, transaction_id, event, reason=None):
        db.execute(
            "INSERT INTO audit_events (id, transaction_id, actor, event, reason) VALUES (?, ?, ?, ?, ?)",
            (str(uuid4()), transaction_id, self.participant, event, reason),
        )
