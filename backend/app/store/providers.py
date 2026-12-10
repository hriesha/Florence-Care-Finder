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
