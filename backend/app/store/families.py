"""Read families and their children."""
import psycopg
from psycopg.rows import dict_row


def get_family(conn: psycopg.Connection, family_id) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, parent_name, tz, quiet_start, quiet_end FROM families WHERE id = %s",
            (family_id,))
        return cur.fetchone()


def children(conn: psycopg.Connection, family_id) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, first_name FROM children WHERE family_id = %s ORDER BY created_at, id",
            (family_id,),
        )
        return cur.fetchall()


def list_families(conn: psycopg.Connection) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT id, parent_name FROM families ORDER BY created_at, id")
        return cur.fetchall()
