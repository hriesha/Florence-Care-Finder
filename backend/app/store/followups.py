"""Follow-up rows. The unique key and the claim step are what make a follow-up fire once."""
from datetime import date, datetime, timedelta

import psycopg
from psycopg.rows import dict_row


def schedule(conn: psycopg.Connection, request_id, kind: str, due_at: datetime,
             due_local_date: date, tz: str) -> bool:
    """False if this request already has this kind of follow-up for that day."""
    return conn.execute(
        """
        INSERT INTO followups (care_request_id, kind, due_at, due_local_date, tz)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (care_request_id, kind, due_local_date) DO NOTHING
        """,
        (request_id, kind, due_at, due_local_date, tz),
    ).rowcount == 1


def record_fired(conn: psycopg.Connection, request_id, kind: str, at: datetime,
                 local_date: date, tz: str) -> bool:
    """Log something that just happened (the chase email) under the same once-a-day key."""
    return conn.execute(
        """
        INSERT INTO followups (care_request_id, kind, due_at, due_local_date, tz, status, fired_at)
        VALUES (%s, %s, %s, %s, %s, 'fired', %s)
        ON CONFLICT (care_request_id, kind, due_local_date) DO NOTHING
        """,
        (request_id, kind, at, local_date, tz, at),
    ).rowcount == 1


def claim_due(conn: psycopg.Connection, now: datetime, reclaim_after: timedelta,
              only_request=None) -> list[dict]:
    """Claim every follow-up that's due, plus any claimed so long ago its worker must have died.

    SKIP LOCKED means two workers never claim the same row.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            UPDATE followups SET status = 'claimed', claimed_at = %(now)s
            WHERE id IN (
                SELECT id FROM followups
                WHERE ((status = 'pending' AND due_at <= %(now)s)
                    OR (status = 'claimed' AND claimed_at < %(stuck)s))
                  AND (%(only)s::uuid IS NULL OR care_request_id = %(only)s::uuid)
                ORDER BY due_at
                FOR UPDATE SKIP LOCKED)
            RETURNING id, care_request_id, kind, due_at, tz
            """,
            {"now": now, "stuck": now - reclaim_after, "only": only_request},
        )
        return cur.fetchall()


def mark_fired(conn: psycopg.Connection, followup_id, now: datetime) -> None:
    conn.execute(
        "UPDATE followups SET status = 'fired', fired_at = %s WHERE id = %s AND status = 'claimed'",
        (now, followup_id),
    )


def postpone(conn: psycopg.Connection, followup_id, due_at: datetime) -> None:
    """Hand a claimed row back for later, e.g. because it's quiet hours."""
    conn.execute(
        "UPDATE followups SET status = 'pending', claimed_at = NULL, due_at = %s WHERE id = %s",
        (due_at, followup_id),
    )


def cancel(conn: psycopg.Connection, followup_id) -> None:
    conn.execute("UPDATE followups SET status = 'cancelled' WHERE id = %s", (followup_id,))


def cancel_open(conn: psycopg.Connection, request_id) -> int:
    """Cancel anything not yet fired for this request. Returns how many."""
    return conn.execute(
        "UPDATE followups SET status = 'cancelled' WHERE care_request_id = %s "
        "AND status IN ('pending', 'claimed')",
        (request_id,),
    ).rowcount


def for_request(conn: psycopg.Connection, request_id) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, kind, due_at, due_local_date, tz, status, fired_at FROM followups "
            "WHERE care_request_id = %s ORDER BY due_at",
            (request_id,),
        )
        return cur.fetchall()
