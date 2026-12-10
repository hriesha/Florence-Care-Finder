"""Starter checklists."""
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def save(conn: psycopg.Connection, family_id, content: dict, message_id=None) -> None:
    conn.execute(
        """
        INSERT INTO checklists (family_id, content, message_id) VALUES (%s, %s, %s)
        ON CONFLICT (family_id) DO UPDATE
            SET content = EXCLUDED.content, message_id = EXCLUDED.message_id, updated_at = now()
        """,
        (family_id, Jsonb(content), message_id),
    )


def get(conn: psycopg.Connection, family_id) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT content, updated_at FROM checklists WHERE family_id = %s", (family_id,))
        return cur.fetchone()
