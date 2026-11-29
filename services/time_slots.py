from dataclasses import dataclass
from sqlite3 import Connection
from uuid import uuid4

SLOT_MINUTES = 60
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")


@dataclass(frozen=True)
class SlotChange:
    action: str
    slot_id: str = ""
    weekday: int = 0
    start_minute: int = 0

    def apply(self, db: Connection) -> str | None:
        current = None
        if self.action in {"edit", "delete"}:
            current = db.execute(
                "SELECT * FROM slots WHERE id = ? AND enabled = 1", (self.slot_id,)
            ).fetchone()
            if current is None:
                return "This time slot is no longer available."
        if self.action == "delete":
            db.execute("UPDATE slots SET enabled = 0 WHERE id = ?", (self.slot_id,))
            return None

        end = self.start_minute + SLOT_MINUTES
        overlap = find_overlap(db, self.weekday, self.start_minute, self.slot_id)
        if overlap:
            return f"This time overlaps the {format_slot_time(overlap['start_minute'])}–{format_slot_time(overlap['end_minute'])} slot."
        if current and (current["weekday"], current["start_minute"]) == (self.weekday, self.start_minute):
            return None

        if current:
            db.execute("UPDATE slots SET enabled = 0 WHERE id = ?", (self.slot_id,))
        new_slot = str(uuid4())
        db.execute(
            "INSERT INTO slots (id, weekday, start_minute, end_minute) VALUES (?, ?, ?, ?)",
            (new_slot, self.weekday, self.start_minute, end),
        )
        if current:
            # Keep the original slot on historical records and carry its settings to the replacement.
            db.execute(
                """INSERT INTO lecturer_availability (lecturer_id, slot_id, allowed, preference, version)
                   SELECT lecturer_id, ?, allowed, preference, version
                   FROM lecturer_availability WHERE slot_id = ?
                   ON CONFLICT(lecturer_id, slot_id) DO UPDATE SET
                       allowed = excluded.allowed, preference = excluded.preference, version = excluded.version""",
                (new_slot, self.slot_id),
            )
            db.execute(
                """INSERT INTO course_preferences (course_id, slot_id, preference)
                   SELECT course_id, ?, preference FROM course_preferences WHERE slot_id = ?""",
                (new_slot, self.slot_id),
            )
            db.execute(
                """INSERT INTO room_unavailability (room_id, slot_id)
                   SELECT room_id, ? FROM room_unavailability WHERE slot_id = ?""",
                (new_slot, self.slot_id),
            )
        return None


@dataclass(frozen=True)
class WeeklySlotGeneration:
    weekdays: tuple[int, ...]
    start_minute: int
    end_minute: int

    def apply(self, db: Connection) -> str | None:
        starts = set(range(self.start_minute, self.end_minute, SLOT_MINUTES))
        new_slots = []
        retired_slots = []
        for weekday in self.weekdays:
            existing = {
                row["start_minute"]: row["id"]
                for row in db.execute(
                    "SELECT id, start_minute FROM slots WHERE enabled = 1 AND weekday = ?", (weekday,)
                )
            }
            retired_slots.extend((existing[start],) for start in existing.keys() - starts)
            new_slots.extend(
                (str(uuid4()), weekday, start, start + SLOT_MINUTES)
                for start in sorted(starts - existing.keys())
            )
        db.executemany("UPDATE slots SET enabled = 0 WHERE id = ?", retired_slots)
        db.executemany(
            "INSERT INTO slots (id, weekday, start_minute, end_minute) VALUES (?, ?, ?, ?)",
            new_slots,
        )
        return None


def find_overlap(db: Connection, weekday: int, start_minute: int, excluded_slot: str = ""):
    return db.execute(
        """SELECT start_minute, end_minute FROM slots
           WHERE enabled = 1 AND id <> ? AND weekday = ?
             AND start_minute < ? AND end_minute > ?
           ORDER BY start_minute LIMIT 1""",
        (excluded_slot, weekday, start_minute + SLOT_MINUTES, start_minute),
    ).fetchone()


def format_slot_time(minutes: int) -> str:
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}"
