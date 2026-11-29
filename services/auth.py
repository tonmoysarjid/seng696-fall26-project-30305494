import hashlib
import secrets
from sqlite3 import Row

import bcrypt

from services.database import DatabaseService

SESSION_SECONDS = 8 * 60 * 60
CREATABLE_ROLES = {"ADMIN": "Admin", "LECTURER": "Lecturer", "STUDENT": "Student"}
ADMIN_MANAGED_ROLES = ("LECTURER", "STUDENT")
# A bcrypt hash of a dummy value keeps unknown-account checks on the same path.
DUMMY_PASSWORD_HASH = b"$2b$12$1LluGZOB5oqT6GW5j/GpDOmT8oqUDUAqGJeAIsenJs6Cg81pDcfzi"


def token_digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def can_reset_password(actor, account) -> bool:
    return actor["email"] != account["email"] and (
        actor["role"] == "SUPERADMIN" or (
            actor["role"] == "ADMIN" and account["role"] in ADMIN_MANAGED_ROLES
        )
    )


class AuthService:
    def __init__(self, database: DatabaseService):
        self.database = database

    def list_users(self, actor_role: str = "SUPERADMIN") -> list[Row]:
        return self.database.query(
            """SELECT id, full_name, email, role, active FROM users
               WHERE ? = 'SUPERADMIN' OR (? = 'ADMIN' AND role IN (?, ?))
               ORDER BY email""",
            (actor_role, actor_role, *ADMIN_MANAGED_ROLES),
        )

    def get_user(self, user_id: str) -> Row | None:
        users = self.database.query(
            "SELECT id, full_name, email, role, active FROM users WHERE id = ?", (user_id,)
        )
        return users[0] if users else None

    def update_user(self, user_id: str, full_name: str, active: bool) -> str | None:
        full_name = full_name.strip()
        if len(full_name) > 120:
            return "Enter a full name of up to 120 characters."
        with self.database.transaction() as connection:
            account = connection.execute("SELECT role, active FROM users WHERE id = ?", (user_id,)).fetchone()
            if account is None:
                return "This user no longer exists."
            if not active and account["active"] and account["role"] == "SUPERADMIN":
                other_admin = connection.execute(
                    "SELECT 1 FROM users WHERE role = 'SUPERADMIN' AND active = 1 AND id <> ? LIMIT 1",
                    (user_id,),
                ).fetchone()
                if other_admin is None:
                    return "The last active superadmin cannot be deactivated."
            connection.execute(
                "UPDATE users SET full_name = ?, active = ? WHERE id = ?",
                (full_name or None, int(active), user_id),
            )
            if not active:
                connection.execute("DELETE FROM login_sessions WHERE user_id = ?", (user_id,))
        return None

    def create_user(self, username: str, password: str, role: str, full_name: str = "") -> str | None:
        """Create an account or return a form validation message."""
        if role not in CREATABLE_ROLES:
            return "Choose Admin, Lecturer, or Student."
        if not username or len(username) > 254:
            return "Enter a username or email of up to 254 characters."
        full_name = full_name.strip()
        if len(full_name) > 120:
            return "Enter a full name of up to 120 characters."
        password_bytes = password.encode("utf-8")
        if len(password) < 8 or len(password_bytes) > 72:
            return "Use at least 8 characters and at most 72 bytes for the password."

        password_hash = bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("ascii")
        created = self.database.execute(
            """
            INSERT INTO users (email, password_hash, role, full_name) VALUES (?, ?, ?, ?)
            ON CONFLICT(email) DO NOTHING
            """,
            (username, password_hash, role, full_name or None),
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

    def reset_password(self, token: str, user_id: str, new_password: str) -> str | None:
        password_bytes = new_password.encode("utf-8")
        if len(new_password) < 8 or len(password_bytes) > 72:
            return "Use at least 8 characters and at most 72 bytes for the new password."
        new_hash = bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("ascii")
        with self.database.transaction() as connection:
            actor = connection.execute(
                """SELECT u.email, u.role FROM users u JOIN login_sessions s ON s.user_id = u.id
                   WHERE s.token_hash = ? AND s.expires_at > unixepoch() AND u.active = 1""",
                (token_digest(token),),
            ).fetchone()
            account = connection.execute(
                "SELECT email, role FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if actor is None or account is None or not can_reset_password(actor, account):
                raise PermissionError("Password reset is not permitted for this account.")
            connection.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user_id))
            connection.execute("DELETE FROM login_sessions WHERE user_id = ?", (user_id,))
        return None

    def change_password(self, token: str, current_password: str, new_password: str) -> str | None:
        current_bytes = current_password.encode("utf-8")
        if not 1 <= len(current_bytes) <= 72:
            return "The current password is incorrect."
        new_bytes = new_password.encode("utf-8")
        if len(new_password) < 8 or len(new_bytes) > 72:
            return "Use at least 8 characters and at most 72 bytes for the new password."

        digest = token_digest(token)
        users = self.database.query(
            """SELECT u.id, u.password_hash FROM users u JOIN login_sessions s ON s.user_id = u.id
               WHERE s.token_hash = ? AND s.expires_at > unixepoch() AND u.active = 1""",
            (digest,),
        )
        if not users:
            return "Your session has expired. Sign in again to change your password."
        user = users[0]
        try:
            valid = bcrypt.checkpw(current_bytes, user["password_hash"].encode("utf-8"))
        except ValueError:
            valid = False
        if not valid:
            return "The current password is incorrect."
        if current_bytes == new_bytes:
            return "Choose a new password that differs from your current password."

        new_hash = bcrypt.hashpw(new_bytes, bcrypt.gensalt()).decode("ascii")
        with self.database.transaction() as connection:
            updated = connection.execute(
                """UPDATE users SET password_hash = ?
                   WHERE id = ? AND active = 1 AND password_hash = ?
                     AND EXISTS (
                       SELECT 1 FROM login_sessions
                       WHERE user_id = users.id AND token_hash = ? AND expires_at > unixepoch()
                     )""",
                (new_hash, user["id"], user["password_hash"], digest),
            ).rowcount
            if not updated:
                return "Your password or session has changed. Sign in again before retrying."
            connection.execute(
                "DELETE FROM login_sessions WHERE user_id = ? AND token_hash <> ?",
                (user["id"], digest),
            )
        return None

    def sign_out(self, token: str) -> None:
        self.database.execute(
            "DELETE FROM login_sessions WHERE token_hash = ?", (token_digest(token),)
        )
