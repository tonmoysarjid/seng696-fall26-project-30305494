import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

Parameters = Sequence[object] | Mapping[str, object]
TABLES_DIR = Path(__file__).resolve().parents[1] / "databases" / "tables"
SCHEMA_FILES = (
    "timetabling.sql",
    "user.sql",
    "user_roles.sql",
    "user_names.sql",
    "lecturer_accounts.sql",
    "sample_cohort_names.sql",
    "configurable_time_slots.sql",
)
SLOT_REBUILD_INDEX = SCHEMA_FILES.index("configurable_time_slots.sql")


class DatabaseService:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate_through(SLOT_REBUILD_INDEX)
        # Rebuilding slots must keep its name for existing foreign-key references.
        self._migrate_through(SLOT_REBUILD_INDEX + 1, foreign_keys=False)
        if len(SCHEMA_FILES) > SLOT_REBUILD_INDEX + 1:
            self._migrate_through(len(SCHEMA_FILES))

    def _migrate_through(self, target: int, *, foreign_keys: bool = True) -> None:
        with self.transaction(foreign_keys=foreign_keys) as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if not 0 <= version <= len(SCHEMA_FILES):
                raise RuntimeError(f"Unsupported database schema version: {version}")

            if version >= target:
                return
            for filename in SCHEMA_FILES[version:target]:
                schema = (TABLES_DIR / filename).read_text(encoding="utf-8")
                connection.executescript(schema)
            if not foreign_keys and connection.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError("Time slot migration failed foreign-key validation")
            connection.execute(f"PRAGMA user_version = {target}")

    @contextmanager
    def transaction(self, *, write: bool = True, foreign_keys: bool = True) -> Iterator[sqlite3.Connection]:
        """Use one connection for a unit of work and roll it back on failure."""
        connection = sqlite3.connect(self.path, autocommit=True)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON" if foreign_keys else "PRAGMA foreign_keys = OFF")
            connection.execute("PRAGMA recursive_triggers = ON")
            if not write:
                connection.execute("PRAGMA query_only = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield connection
                connection.execute("COMMIT")
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
        finally:
            connection.close()

    def query(self, sql: str, parameters: Parameters = ()) -> list[sqlite3.Row]:
        with self.transaction(write=False) as connection:
            return connection.execute(sql, parameters).fetchall()

    def execute(self, sql: str, parameters: Parameters = ()) -> int:
        """Execute a parameterized statement and return the affected row count."""
        with self.transaction() as connection:
            return connection.execute(sql, parameters).rowcount
