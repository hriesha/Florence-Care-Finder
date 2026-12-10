"""Read providers and their parent notes."""
import psycopg
from psycopg.rows import dict_row


def providers_by_specialty(conn: psycopg.Connection, specialty: str) -> list[dict]:
    """Every provider in a specialty, with a count and average of parent-note sentiment."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT p.id, p.name, p.specialty, p.subspecialties, p.lat, p.lng, p.address,
                   p.email, p.phone,
                   p.accepted_plans, p.accepted_plans_verified_at,
                   p.accepting_new, p.accepting_new_verified_at,
                   p.next_opening_days, p.next_opening_verified_at,
                   count(n.id)::int            AS note_count,
                   avg(n.sentiment)::float     AS note_sentiment
            FROM providers p
            LEFT JOIN provider_notes n ON n.provider_id = p.id
            WHERE p.specialty = %s
            GROUP BY p.id
            ORDER BY p.name
            """,
            (specialty,),
        )
        return cur.fetchall()


def get_provider(conn: psycopg.Connection, provider_id) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, name, specialty, address, email, phone FROM providers WHERE id = %s",
            (provider_id,),
        )
        return cur.fetchone()


def find_by_name(conn: psycopg.Connection, name: str) -> dict | None:
    """Look a provider up in the directory by name: exact first, then a name containing it."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT id, name, specialty, subspecialties, address, email, phone, accepted_plans
            FROM providers
            WHERE lower(name) = lower(%(n)s) OR name ILIKE '%%' || %(n)s || '%%'
            ORDER BY (lower(name) = lower(%(n)s)) DESC, name LIMIT 1
            """,
            {"n": name.strip()},
        )
        return cur.fetchone()


def known_plans(conn: psycopg.Connection) -> list[str]:
    """Every plan name any provider lists, so a misspelled plan can be matched to a real one."""
    rows = conn.execute(
        "SELECT DISTINCT unnest(accepted_plans) AS plan FROM providers "
        "WHERE accepted_plans IS NOT NULL ORDER BY plan"
    ).fetchall()
    return [r[0] for r in rows]
