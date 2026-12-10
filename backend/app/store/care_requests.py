"""Care requests, their state changes and their shortlists."""
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

OPEN_STATES = ("searching", "shortlisted", "drafted", "approved", "sent", "awaiting_reply")


def create_request(conn: psycopg.Connection, family_id, child_id, need: str, message_id=None) -> dict:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            INSERT INTO care_requests (family_id, child_id, need) VALUES (%s, %s, %s)
            RETURNING id, family_id, child_id, need, state, specialty, preferences
            """,
            (family_id, child_id, need),
        )
        row = cur.fetchone()
    conn.execute(
        """
        INSERT INTO care_request_events (care_request_id, from_state, to_state, reason, message_id, created_at)
        VALUES (%s, NULL, 'searching', 'Dana asked for care', %s, clock_timestamp())
        """,
        (row["id"], message_id),
    )
    return row


def open_request(conn: psycopg.Connection, family_id) -> dict | None:
    """The family's most recent request that's still in play."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT id, family_id, child_id, need, state, specialty, preferences, chosen_provider
            FROM care_requests
            WHERE family_id = %s AND state = ANY(%s)
            ORDER BY created_at DESC, id LIMIT 1
            """,
            (family_id, list(OPEN_STATES)),
        )
        return cur.fetchone()


def latest_request(conn: psycopg.Connection, family_id) -> dict | None:
    """The family's newest request in any state, for the demo panel."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, state, specialty FROM care_requests WHERE family_id = %s "
            "ORDER BY created_at DESC, id LIMIT 1",
            (family_id,),
        )
        return cur.fetchone()


def set_search(conn: psycopg.Connection, request_id, specialty: str | None, preferences: dict) -> None:
    conn.execute(
        "UPDATE care_requests SET specialty = %s, preferences = %s, updated_at = now() WHERE id = %s",
        (specialty, Jsonb(preferences), request_id),
    )


def set_state(conn: psycopg.Connection, request_id, to_state: str, reason: str, message_id=None) -> None:
    """Move a request and log why. The log row is written even when the state doesn't change.
    Events are stamped with the wall clock so several in one transaction keep their order."""
    from_state = conn.execute(
        "SELECT state FROM care_requests WHERE id = %s FOR UPDATE", (request_id,)
    ).fetchone()[0]
    conn.execute(
        "UPDATE care_requests SET state = %s, updated_at = now() WHERE id = %s", (to_state, request_id)
    )
    conn.execute(
        """
        INSERT INTO care_request_events (care_request_id, from_state, to_state, reason, message_id, created_at)
        VALUES (%s, %s, %s, %s, %s, clock_timestamp())
        """,
        (request_id, from_state, to_state, reason, message_id),
    )


def save_shortlist(conn: psycopg.Connection, request_id, rows: list[dict]) -> int:
    """Store a ranking as the next version. rows: provider_id, score, breakdown, unknowns."""
    version = conn.execute(
        "SELECT coalesce(max(version), 0) + 1 FROM shortlists WHERE care_request_id = %s",
        (request_id,),
    ).fetchone()[0]
    for rank, row in enumerate(rows, 1):
        conn.execute(
            """
            INSERT INTO shortlists (care_request_id, provider_id, rank, score, breakdown, unknowns, version)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (request_id, row["provider_id"], rank, row["score"],
             Jsonb(row["breakdown"]), Jsonb(row["unknowns"]), version),
        )
    return version


def current_shortlist(conn: psycopg.Connection, request_id) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT s.rank, s.score, s.breakdown, s.unknowns, s.version, p.id AS provider_id, p.name
            FROM shortlists s JOIN providers p ON p.id = s.provider_id
            WHERE s.care_request_id = %(id)s
              AND s.version = (SELECT max(version) FROM shortlists WHERE care_request_id = %(id)s)
            ORDER BY s.rank
            """,
            {"id": request_id},
        )
        return cur.fetchall()


def get_request(conn: psycopg.Connection, request_id) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT id, family_id, child_id, need, state, specialty, preferences, chosen_provider,
                   created_at, updated_at
            FROM care_requests WHERE id = %s
            """,
            (request_id,),
        )
        return cur.fetchone()


def set_chosen(conn: psycopg.Connection, request_id, provider_id) -> None:
    conn.execute(
        "UPDATE care_requests SET chosen_provider = %s, updated_at = now() WHERE id = %s",
        (provider_id, request_id),
    )


def events(conn: psycopg.Connection, request_id) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT from_state, to_state, reason, created_at FROM care_request_events "
            "WHERE care_request_id = %s ORDER BY created_at, id",
            (request_id,),
        )
        return cur.fetchall()


def states_by_specialty(conn: psycopg.Connection, family_id) -> dict[str, dict]:
    """Newest request per specialty: {specialty: {id, state}}. Drives checklist progress."""
    rows = conn.execute(
        """
        SELECT DISTINCT ON (specialty) specialty, id, state FROM care_requests
        WHERE family_id = %s AND specialty IS NOT NULL
        ORDER BY specialty, created_at DESC
        """,
        (family_id,),
    ).fetchall()
    return {specialty: {"id": str(rid), "state": state} for specialty, rid, state in rows}


def count_requests(conn: psycopg.Connection, family_id) -> int:
    return conn.execute("SELECT count(*) FROM care_requests WHERE family_id = %s", (family_id,)).fetchone()[0]
