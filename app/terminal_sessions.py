"""Internal single-use tickets bound to a live login session and owned project."""
from contextlib import closing
from hashlib import sha256
import re
import secrets
import time

from app.db import connect

TICKET_TTL_SECONDS = 60
_SESSION = re.compile(r"[A-Za-z0-9_-]{64}")
_TICKET = re.compile(r"[A-Za-z0-9_-]{43}")
_LEGACY_COLUMNS = {"user_id", "ticket_hash", "expires"}
_BOUND_COLUMNS = _LEGACY_COLUMNS | {"session_hash", "project_id"}


class TerminalAuthorizationDenied(PermissionError):
    """No authorized live session/project pair was supplied."""


def init_terminal_sessions():
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(terminal_tickets)")}
        if columns == _LEGACY_COLUMNS:
            # Legacy tickets have no session/project binding. Invalidate them
            # atomically instead of attempting to infer authorization.
            db.execute("DROP TABLE terminal_tickets")
        elif columns and columns != _BOUND_COLUMNS:
            raise RuntimeError("Unexpected terminal ticket schema")
        db.execute("""
            CREATE TABLE IF NOT EXISTS terminal_tickets (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                ticket_hash TEXT NOT NULL UNIQUE,
                session_hash TEXT NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                expires INTEGER NOT NULL
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS terminal_tickets_expiry
            ON terminal_tickets(expires)
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS terminal_tickets_session
            ON terminal_tickets(session_hash)
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS terminal_tickets_project
            ON terminal_tickets(project_id)
        """)


def _digest(value: str) -> str:
    return sha256(value.encode("ascii")).hexdigest()


def _valid_context(user_id: int, session_token: str, project_id: int) -> bool:
    # Matches the existing issue_session() token_urlsafe(48) cookie format.
    return (type(user_id) is int and 0 < user_id <= 2**63 - 1
            and type(project_id) is int and 0 < project_id <= 2**63 - 1
            and isinstance(session_token, str) and _SESSION.fullmatch(session_token) is not None)


def _session_expiry(db, user_id: int, session_hash: str, project_id: int, now: int):
    row = db.execute("""
        SELECT s.expires FROM sessions AS s
        JOIN projects AS p ON p.user_id = s.user_id
        WHERE s.token_hash = ? AND s.user_id = ? AND p.id = ? AND s.expires > ?
    """, (session_hash, user_id, project_id, now)).fetchone()
    return row["expires"] if row is not None else None


def issue_terminal_ticket(user_id: int, *, session_token: str, project_id: int) -> str:
    """Trusted internal caller only; pass the actual authenticated login cookie.

    The session and project are revalidated in the same write transaction.
    At most one ticket exists per account, replacing any previous ticket.
    """
    if not _valid_context(user_id, session_token, project_id):
        raise TerminalAuthorizationDenied("Terminal authorization denied")
    session_hash = _digest(session_token)
    ticket = secrets.token_urlsafe(32)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expiry = _session_expiry(db, user_id, session_hash, project_id, now)
        if expiry is None:
            raise TerminalAuthorizationDenied("Terminal authorization denied")
        db.execute("DELETE FROM terminal_tickets WHERE expires <= ?", (now,))
        db.execute("""
            INSERT INTO terminal_tickets(user_id, ticket_hash, session_hash, project_id, expires)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                ticket_hash=excluded.ticket_hash, session_hash=excluded.session_hash,
                project_id=excluded.project_id, expires=excluded.expires
        """, (user_id, _digest(ticket), session_hash, project_id,
              min(now + TICKET_TTL_SECONDS, expiry)))
    return ticket


def consume_terminal_ticket(user_id: int, ticket: str, *,
                            session_token: str, project_id: int) -> bool:
    """Atomically consume only for the same live login session and owned project."""
    if (not _valid_context(user_id, session_token, project_id)
            or not isinstance(ticket, str) or not _TICKET.fullmatch(ticket)):
        return False
    session_hash = _digest(session_token)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute("DELETE FROM terminal_tickets WHERE expires <= ?", (now,))
        if _session_expiry(db, user_id, session_hash, project_id, now) is None:
            return False
        result = db.execute("""
            DELETE FROM terminal_tickets
            WHERE user_id = ? AND ticket_hash = ? AND session_hash = ?
              AND project_id = ? AND expires > ?
        """, (user_id, _digest(ticket), session_hash, project_id, now))
        return result.rowcount == 1


def revoke_terminal_tickets(user_id: int) -> None:
    """Explicit revocation; session or project deletion also cascades."""
    with closing(connect()) as db, db:
        db.execute("DELETE FROM terminal_tickets WHERE user_id = ?", (user_id,))
