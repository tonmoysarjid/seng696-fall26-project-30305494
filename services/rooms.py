from contextlib import nullcontext


class RoomService:
    def __init__(self, database):
        self.database = database

    def list_rooms(self):
        return self.database.query(
            """SELECT r.id, r.name, r.capacity, r.operational,
                      group_concat(re.equipment_name, ', ' ORDER BY re.equipment_name) AS equipment
               FROM rooms r LEFT JOIN room_equipment re ON re.room_id = r.id
               GROUP BY r.id ORDER BY r.id COLLATE NOCASE, r.id"""
        )

    def equipment_options(self):
        return [row["name"] for row in self.database.query("SELECT name FROM equipment ORDER BY name")]

    def create_room(self, code, name, capacity, equipment, *, connection=None):
        code, name = code.strip().upper(), name.strip()
        if not 1 <= len(code) <= 32 or not 1 <= len(name) <= 120:
            return "Enter a room code of up to 32 characters and a name of up to 120 characters."
        if not 1 <= capacity <= 2**63 - 1:
            return "Enter a positive room capacity."

        transaction = self.database.transaction() if connection is None else nullcontext(connection)
        with transaction as db:
            if db.execute("SELECT 1 FROM rooms WHERE id = ? COLLATE NOCASE", (code,)).fetchone():
                return "A room with this code already exists."
            if not self.valid_equipment(db, equipment):
                return "Choose equipment from the available options."
            db.execute("INSERT INTO rooms (id, name, capacity) VALUES (?, ?, ?)", (code, name, capacity))
            self.save_equipment(db, code, equipment)
        return None

    def get_room(self, room_id):
        with self.database.transaction(write=False) as db:
            room = db.execute(
                "SELECT id AS code, name, capacity, operational FROM rooms WHERE id = ?", (room_id,)
            ).fetchone()
            if room is None:
                return None
            equipment = db.execute("SELECT equipment_name FROM room_equipment WHERE room_id = ?", (room_id,))
            return {**dict(room), "selected": [row["equipment_name"] for row in equipment]}

    def update_room(self, db, code, name, capacity, equipment, operational):
        name = name.strip()
        if not 1 <= len(name) <= 120:
            return "Enter a room name of up to 120 characters."
        if not 1 <= capacity <= 2**63 - 1:
            return "Enter a positive room capacity."
        if not self.valid_equipment(db, equipment):
            return "Choose equipment from the available options."
        changed = db.execute(
            """UPDATE rooms SET name = ?, capacity = ?, operational = ?, version = version + 1
               WHERE id = ?""", (name, capacity, operational, code)
        ).rowcount
        if not changed:
            return "This room is no longer available."
        db.execute("DELETE FROM room_equipment WHERE room_id = ?", (code,))
        self.save_equipment(db, code, equipment)
        return None

    @staticmethod
    def valid_equipment(db, equipment):
        return set(equipment).issubset(row["name"] for row in db.execute("SELECT name FROM equipment"))

    @staticmethod
    def save_equipment(db, code, equipment):
        db.executemany(
            "INSERT INTO room_equipment (room_id, equipment_name) VALUES (?, ?)",
            [(code, item) for item in sorted(set(equipment))],
        )
