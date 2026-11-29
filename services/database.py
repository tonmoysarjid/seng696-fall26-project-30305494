import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

Parameters = Sequence[object] | Mapping[str, object]
TABLES_DIR = Path(__file__).resolve().parents[1] / "databases" / "tables"
SCHEMA_FILES = ("timetabling.sql", "user.sql", "user_roles.sql", "user_names.sql", "lecturer_accounts.sql")


class DatabaseService:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if not 0 <= version <= len(SCHEMA_FILES):
                raise RuntimeError(f"Unsupported database schema version: {version}")

            for filename in SCHEMA_FILES[version:]:
                schema = (TABLES_DIR / filename).read_text(encoding="utf-8")
                connection.executescript(schema)
            if version < len(SCHEMA_FILES):
                connection.execute(f"PRAGMA user_version = {len(SCHEMA_FILES)}")

    @contextmanager
    def transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        """Use one connection for a unit of work and roll it back on failure."""
        connection = sqlite3.connect(self.path, autocommit=True)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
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
