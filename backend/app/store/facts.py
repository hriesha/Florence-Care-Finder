"""Read what Florence currently knows about a family."""
import psycopg


def current_facts(conn: psycopg.Connection, family_id, child_id=None) -> dict[str, str]:
    """Current value per key: family-wide facts, plus this child's. Superseded rows are skipped."""
    rows = conn.execute(
        """
        SELECT key, value FROM facts
        WHERE family_id = %s
          AND superseded_by IS NULL
          AND (child_id IS NULL OR child_id = %s)
        ORDER BY child_id NULLS FIRST
        """,
        (family_id, child_id),
    ).fetchall()
    return dict(rows)


def current_fact_rows(conn: psycopg.Connection, family_id, child_id=None) -> dict[str, dict]:
    """Like current_facts, but each key maps to {id, value} so a draft can cite the facts it used."""
    rows = conn.execute(
        """
        SELECT key, id, value FROM facts
        WHERE family_id = %s AND superseded_by IS NULL
          AND (child_id IS NULL OR child_id = %s)
        ORDER BY child_id NULLS FIRST
        """,
        (family_id, child_id),
    ).fetchall()
    return {key: {"id": fact_id, "value": value} for key, fact_id, value in rows}


def set_fact(conn: psycopg.Connection, family_id, child_id, key: str, value: str,
             source_message_id, source_quote: str) -> bool:
    """Record a fact with where it came from. Returns False if we already knew exactly this.

    A changed value never overwrites: the old row is pointed at the new one and kept.
    """
    old = conn.execute(
        """
        SELECT id, value FROM facts
        WHERE family_id = %s AND key = %s AND superseded_by IS NULL
          AND child_id IS NOT DISTINCT FROM %s
        FOR UPDATE
        """,
        (family_id, key, child_id),
    ).fetchone()
    if old and old[1] == value:
        return False
    new_id = conn.execute("SELECT gen_random_uuid()").fetchone()[0]
    if old:
        conn.execute("UPDATE facts SET superseded_by = %s WHERE id = %s", (new_id, old[0]))
    conn.execute(
        """
        INSERT INTO facts (id, family_id, child_id, key, value, source_message_id, source_quote)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (new_id, family_id, child_id, key, value, source_message_id, source_quote),
    )
    return True


def fact_sources(conn: psycopg.Connection, family_id, child_id=None) -> list[dict]:
    """Current facts with the words they came from, for showing Dana what Florence has on file."""
    rows = conn.execute(
        """
        SELECT key, value, source_quote FROM facts
        WHERE family_id = %s AND superseded_by IS NULL
          AND (child_id IS NULL OR child_id = %s)
        ORDER BY created_at, key
        """,
        (family_id, child_id),
    ).fetchall()
    return [{"key": k, "value": v, "quote": q} for k, v, q in rows]
