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
