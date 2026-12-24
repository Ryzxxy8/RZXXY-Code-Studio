"""Internal, single-use terminal ticket storage. No execution or public routes."""
from contextlib import closing
from hashlib import sha256
import secrets
import time

from app.db import connect

TICKET_TTL_SECONDS = 60


def init_terminal_sessions():
    with closing(connect()) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS terminal_tickets (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                ticket_hash TEXT NOT NULL UNIQUE,
                expires INTEGER NOT NULL
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS terminal_tickets_expiry
            ON terminal_tickets(expires)
        """)


def _digest(ticket: str) -> str:
    return sha256(ticket.encode("ascii")).hexdigest()


def issue_terminal_ticket(user_id: int) -> str:
    """For trusted internal callers only; replaces any previous ticket for this user."""
    ticket = secrets.token_urlsafe(32)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute("DELETE FROM terminal_tickets WHERE expires <= ?", (now,))
        db.execute("""
            INSERT INTO terminal_tickets(user_id, ticket_hash, expires)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                ticket_hash=excluded.ticket_hash, expires=excluded.expires
        """, (user_id, _digest(ticket), now + TICKET_TTL_SECONDS))
    return ticket


def consume_terminal_ticket(user_id: int, ticket: str) -> bool:
    """Atomically consume an unexpired ticket belonging to the authenticated user."""
    if not isinstance(ticket, str) or len(ticket) != 43 or not ticket.isascii():
        return False
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute("DELETE FROM terminal_tickets WHERE expires <= ?", (now,))
        result = db.execute("""
            DELETE FROM terminal_tickets
            WHERE user_id = ? AND ticket_hash = ? AND expires > ?
        """, (user_id, _digest(ticket), now))
        return result.rowcount == 1


def revoke_terminal_tickets(user_id: int) -> None:
    """Invalidate outstanding tickets for the specified user."""
    with closing(connect()) as db, db:
        db.execute("DELETE FROM terminal_tickets WHERE user_id = ?", (user_id,))
