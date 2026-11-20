import hashlib
import secrets
from sqlite3 import Row

import bcrypt

from services.database import DatabaseService

SESSION_SECONDS = 8 * 60 * 60
CREATABLE_ROLES = {"ADMIN": "Admin", "LECTURER": "Lecturer", "STUDENT": "Student"}
# A bcrypt hash of a dummy value keeps unknown-account checks on the same path.
DUMMY_PASSWORD_HASH = b"$2b$12$1LluGZOB5oqT6GW5j/GpDOmT8oqUDUAqGJeAIsenJs6Cg81pDcfzi"


def token_digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


class AuthService:
    def __init__(self, database: DatabaseService):
        self.database = database

    def create_user(self, username: str, password: str, role: str) -> str | None:
        """Create an account or return a form validation message."""
        if role not in CREATABLE_ROLES:
            return "Choose Admin, Lecturer, or Student."
        if not username or len(username) > 254:
            return "Enter a username or email of up to 254 characters."
        password_bytes = password.encode("utf-8")
        if len(password) < 8 or len(password_bytes) > 72:
            return "Use at least 8 characters and at most 72 bytes for the password."

        password_hash = bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("ascii")
        created = self.database.execute(
            """
            INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?)
            ON CONFLICT(email) DO NOTHING
            """,
            (username, password_hash, role),
        )
        if created == 0:
            return "That username or email is already in use."
        return None

    def sign_in(self, username: str, password: str, old_token: str | None) -> str | None:
        password_bytes = password.encode("utf-8")
        if not username or len(username) > 254 or not 1 <= len(password_bytes) <= 72:
            return None

        users = self.database.query(
            "SELECT id, password_hash FROM users WHERE email = ? AND active = 1",
            (username,),
        )
        user = users[0] if users else None
        password_hash = user["password_hash"].encode("utf-8") if user else DUMMY_PASSWORD_HASH
        try:
            valid = bcrypt.checkpw(password_bytes, password_hash)
        except ValueError:
            return None
        if user is None or not valid:
            return None

        token = secrets.token_urlsafe(32)
        with self.database.transaction() as connection:
            created = connection.execute(
                """
                INSERT INTO login_sessions (token_hash, user_id, created_at, expires_at)
                SELECT ?, id, unixepoch(), unixepoch() + ?
                FROM users WHERE id = ? AND active = 1 AND password_hash = ?
                """,
                (token_digest(token), SESSION_SECONDS, user["id"], user["password_hash"]),
            ).rowcount
            if created != 1:
                return None
            if old_token:
                connection.execute(
                    "DELETE FROM login_sessions WHERE token_hash = ?", (token_digest(old_token),)
                )
        return token

    def session_user(self, token: str) -> Row | None:
        users = self.database.query(
            """
            SELECT users.email, users.role
            FROM login_sessions JOIN users ON users.id = login_sessions.user_id
            WHERE token_hash = ? AND expires_at > unixepoch() AND users.active = 1
            """,
            (token_digest(token),),
        )
        return users[0] if users else None

    def sign_out(self, token: str) -> None:
        self.database.execute(
            "DELETE FROM login_sessions WHERE token_hash = ?", (token_digest(token),)
        )
