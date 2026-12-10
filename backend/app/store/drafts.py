"""Drafts, approvals and the outbox. A draft is approved as one exact version and sent at most once."""
import psycopg
from psycopg.rows import dict_row

_COLUMNS = """d.id, d.care_request_id, d.version, d.kind, d.made_by, d.to_address, d.subject, d.body,
              d.fact_ids, d.approved_at, d.created_at, o.sent_at"""


def create_draft(conn: psycopg.Connection, request_id, kind: str, to_address: str,
                 subject: str, body: str, fact_ids: list, made_by: str = "template") -> dict:
    """Add the next version. Earlier versions stay; only the newest can be approved."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            INSERT INTO drafts (care_request_id, version, kind, made_by, to_address, subject, body, fact_ids)
            SELECT %(r)s, coalesce(max(version), 0) + 1, %(kind)s, %(by)s, %(to)s, %(subject)s, %(body)s, %(facts)s
            FROM drafts WHERE care_request_id = %(r)s
            RETURNING id, version, kind, to_address, subject, body
            """,
            {"r": request_id, "kind": kind, "by": made_by, "to": to_address, "subject": subject,
             "body": body, "facts": fact_ids},
        )
        return cur.fetchone()


def florence_already_revised(conn: psycopg.Connection, request_id, kind: str) -> bool:
    """Has Florence already had her one go at rewording this kind of draft?"""
    return conn.execute(
        "SELECT EXISTS (SELECT 1 FROM drafts WHERE care_request_id = %s AND kind = %s AND made_by = 'florence')",
        (request_id, kind),
    ).fetchone()[0]


def latest_draft(conn: psycopg.Connection, request_id) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT {_COLUMNS} FROM drafts d LEFT JOIN outbox o ON o.draft_id = d.id
            WHERE d.care_request_id = %s ORDER BY d.version DESC LIMIT 1
            """,
            (request_id,),
        )
        return cur.fetchone()


def first_sent(conn: psycopg.Connection, request_id) -> dict | None:
    """The original request that went to the office."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT {_COLUMNS} FROM drafts d JOIN outbox o ON o.draft_id = d.id
            WHERE d.care_request_id = %s ORDER BY o.sent_at LIMIT 1
            """,
            (request_id,),
        )
        return cur.fetchone()


def approve(conn: psycopg.Connection, draft_id, message_id) -> bool:
    """Tie Dana's yes to this exact version. False if it was already approved."""
    return conn.execute(
        """
        UPDATE drafts SET approved_at = clock_timestamp(), approved_by_message = %s
        WHERE id = %s AND approved_at IS NULL
        """,
        (message_id, draft_id),
    ).rowcount == 1


def send(conn: psycopg.Connection, draft_id) -> bool:
    """Put an approved draft in the outbox. The unique key makes a second send a no-op."""
    return conn.execute(
        """
        INSERT INTO outbox (draft_id)
        SELECT id FROM drafts WHERE id = %s AND approved_at IS NOT NULL
        ON CONFLICT (draft_id) DO NOTHING
        """,
        (draft_id,),
    ).rowcount == 1


def outbox(conn: psycopg.Connection, request_id) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT d.version, d.kind, d.to_address, d.subject, o.sent_at, o.status
            FROM outbox o JOIN drafts d ON d.id = o.draft_id
            WHERE d.care_request_id = %s ORDER BY o.sent_at
            """,
            (request_id,),
        )
        return cur.fetchall()
