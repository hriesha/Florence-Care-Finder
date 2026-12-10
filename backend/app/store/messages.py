"""The thread. Messages are append only; the one thing set later is which turn a text landed in."""
import uuid
from datetime import datetime

import psycopg
from psycopg.rows import dict_row


def add_message(conn: psycopg.Connection, family_id, direction: str, body: str,
                turn_id=None, received_at: datetime | None = None) -> uuid.UUID:
    return conn.execute(
        """
        INSERT INTO messages (family_id, direction, body, turn_id, received_at)
        VALUES (%s, %s, %s, %s, coalesce(%s, clock_timestamp()))
        RETURNING id
        """,
        (family_id, direction, body, turn_id, received_at),
    ).fetchone()[0]


def open_burst(conn: psycopg.Connection, family_id) -> list[dict]:
    """Texts from the parent that haven't been read as a turn yet, oldest first. Locks them."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT id, body, received_at FROM messages
            WHERE family_id = %s AND direction = 'in' AND turn_id IS NULL
            ORDER BY received_at, id
            FOR UPDATE SKIP LOCKED
            """,
            (family_id,),
        )
        return cur.fetchall()


def close_burst(conn: psycopg.Connection, message_ids: list, turn_id) -> None:
    conn.execute(
        "UPDATE messages SET turn_id = %s WHERE id = ANY(%s) AND turn_id IS NULL",
        (turn_id, message_ids),
    )


def families_with_open_bursts(conn: psycopg.Connection) -> list:
    rows = conn.execute(
        "SELECT DISTINCT family_id FROM messages WHERE direction = 'in' AND turn_id IS NULL"
    ).fetchall()
    return [r[0] for r in rows]


def thread(conn: psycopg.Connection, family_id) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT id, direction, body, turn_id, received_at FROM messages
            WHERE family_id = %s ORDER BY received_at, id
            """,
            (family_id,),
        )
        return cur.fetchall()


def last_out(conn: psycopg.Connection, family_id) -> str | None:
    """The last thing Florence texted, so a bare "1" or "yes" can be read against it."""
    row = conn.execute(
        "SELECT body FROM messages WHERE family_id = %s AND direction = 'out' "
        "ORDER BY received_at DESC LIMIT 1", (family_id,)).fetchone()
    return row[0] if row else None
