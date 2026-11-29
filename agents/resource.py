import json
import sqlite3
from uuid import uuid4

from agents.messaging import MessageAgent


class ResourceAgent(MessageAgent):
    async def handle(self, sender, message_id, action, data):
        owner = "course@localhost" if action == "hold" else "coordinator@localhost"
        if sender != owner:
            return {"error": "UNAUTHORIZED_SENDER"}
        with self.database.transaction() as db:
            previous = db.execute("SELECT response FROM inbox WHERE message_id = ?", (message_id,)).fetchone()
            if previous:
                return json.loads(previous["response"])
            transaction = db.execute(
                "SELECT * FROM scheduling_transactions WHERE id = ?", (data["transaction_id"],)
            ).fetchone()
            if not transaction:
                return {"error": "UNKNOWN_TRANSACTION"}

            if action in {"hold", "prepare"} and not db.execute(
                "SELECT 1 FROM slots WHERE id = json_extract(?, '$.slot_id') AND enabled = 1",
                (transaction["candidate"],),
            ).fetchone():
                return {"error": "TIME_SLOT_UNAVAILABLE"}

            if action == "hold":
                reply = self.hold(db, transaction)
            elif action == "prepare":
                error = self.validate(db, transaction["session_id"], json.loads(transaction["candidate"]))
                reply = {"error": error} if error else self.prepare(db, transaction["id"], data["hold_id"])
            elif action == "decision":
                reply = self.apply_decision(db, transaction["id"])
            elif action == "cancel":
                reply = self.cancel(db, transaction["id"])
            else:
                return {"error": "INVALID_ACTION"}
            db.execute("INSERT INTO inbox VALUES (?, ?)", (message_id, json.dumps(reply)))
            db.execute(
                "INSERT INTO audit_events (id, transaction_id, actor, event, reason) VALUES (?, ?, ?, ?, ?)",
                (str(uuid4()), transaction["id"], self.participant, action.upper(), reply.get("error")),
            )
            return reply

    def hold(self, db, transaction):
        transaction_id = transaction["id"]
        if db.execute("SELECT 1 FROM decisions WHERE transaction_id = ?", (transaction_id,)).fetchone():
            return {"error": "DECISION_ALREADY_RECORDED"}
        if transaction["epoch_id"] != db.execute("SELECT max(id) FROM scheduling_epochs").fetchone()[0]:
            return {"error": "STALE_EPOCH"}
        candidate = json.loads(transaction["candidate"])
        resource_id = candidate[self.resource_key]
        slot_id = candidate["slot_id"]
        db.execute(
            f"""UPDATE resource_holds SET state = 'RELEASED'
                WHERE {self.resource_key} IS NOT NULL AND state = 'HELD'
                  AND julianday(expires_at) <= julianday('now')"""
        )
        error = self.validate(db, transaction["session_id"], candidate)
        if error:
            return {"error": error}
        current_hold = db.execute(
            f"""SELECT id FROM resource_holds WHERE transaction_id = ?
                AND {self.resource_key} = ? AND state = 'HELD'""",
            (transaction_id, resource_id),
        ).fetchone()
        if current_hold:
            return {"hold_id": current_hold["id"]}
        hold_id = str(uuid4())
        try:
            db.execute(
                f"""INSERT INTO resource_holds (id, transaction_id, {self.resource_key}, slot_id, state, expires_at, version)
                    VALUES (?, ?, ?, ?, 'HELD', strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '+20 seconds'), ?)""",
                (hold_id, transaction_id, resource_id, slot_id, candidate[self.version_key]),
            )
        except sqlite3.IntegrityError:
            return {"error": self.busy_reason}
        return {"hold_id": hold_id}

    def prepare(self, db, transaction_id, hold_id):
        prepared = db.execute(
            f"""UPDATE resource_holds SET state = 'PREPARED'
                WHERE id = ? AND transaction_id = ? AND {self.resource_key} IS NOT NULL
                  AND (state = 'PREPARED' OR (state = 'HELD' AND julianday(expires_at) > julianday('now')))
                  AND NOT EXISTS (SELECT 1 FROM decisions WHERE transaction_id = ?)""",
            (hold_id, transaction_id, transaction_id),
        ).rowcount
        return {"prepared": True} if prepared == 1 else {"error": "HOLD_MISSING_OR_EXPIRED"}

    def apply_decision(self, db, transaction_id):
        decision = db.execute("SELECT * FROM decisions WHERE transaction_id = ?", (transaction_id,)).fetchone()
        if not decision:
            return {"error": "NO_DURABLE_DECISION"}
        if db.execute(
            "SELECT 1 FROM decision_receipts WHERE decision_id = ? AND participant = ?",
            (decision["id"], self.participant),
        ).fetchone():
            return {"ack": True}
        invalidated = db.execute(
            "SELECT 1 FROM assignments WHERE transaction_id = ? AND state = 'INVALIDATED'", (transaction_id,)
        ).fetchone()
        if decision["outcome"] == "COMMIT" and not invalidated:
            changed = db.execute(
                f"""UPDATE resource_holds SET state = 'COMMITTED' WHERE transaction_id = ?
                    AND {self.resource_key} IS NOT NULL AND state = 'PREPARED'""",
                (transaction_id,),
            ).rowcount
            if changed != 1:
                return {"error": "PREPARED_HOLD_MISSING"}
        else:
            db.execute(
                f"""UPDATE resource_holds SET state = 'RELEASED' WHERE transaction_id = ?
                    AND {self.resource_key} IS NOT NULL AND state IN ('HELD', 'PREPARED')""",
                (transaction_id,),
            )
        db.execute(
            "INSERT INTO decision_receipts (decision_id, participant) VALUES (?, ?)",
            (decision["id"], self.participant),
        )
        return {"ack": True}

    def cancel(self, db, transaction_id):
        if not db.execute(
            "SELECT 1 FROM assignments WHERE transaction_id = ? AND state = 'INVALIDATED'", (transaction_id,)
        ).fetchone():
            return {"error": "ASSIGNMENT_NOT_INVALIDATED"}
        db.execute(
            f"""UPDATE resource_holds SET state = 'RELEASED' WHERE transaction_id = ?
                AND {self.resource_key} IS NOT NULL AND state IN ('HELD', 'PREPARED', 'COMMITTED')""",
            (transaction_id,),
        )
        return {"ack": True}
