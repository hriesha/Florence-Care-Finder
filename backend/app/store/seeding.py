"""Upserts used by scripts/seed.py. Every row has a fixed id, so running the seed again changes nothing."""
import psycopg


def upsert_family(conn: psycopg.Connection, row: dict) -> None:
    conn.execute(
        """
        INSERT INTO families (id, parent_name, phone, tz)
        VALUES (%(id)s, %(parent_name)s, %(phone)s, %(tz)s)
        ON CONFLICT (id) DO UPDATE
            SET parent_name = EXCLUDED.parent_name, phone = EXCLUDED.phone, tz = EXCLUDED.tz
        """,
        row,
    )


def upsert_child(conn: psycopg.Connection, row: dict) -> None:
    conn.execute(
        """
        INSERT INTO children (id, family_id, first_name)
        VALUES (%(id)s, %(family_id)s, %(first_name)s)
        ON CONFLICT (id) DO UPDATE SET first_name = EXCLUDED.first_name
        """,
        row,
    )


def insert_message(conn: psycopg.Connection, row: dict) -> None:
    # Messages are append only: an existing row is left alone.
    conn.execute(
        """
        INSERT INTO messages (id, family_id, direction, body, turn_id, received_at)
        VALUES (%(id)s, %(family_id)s, %(direction)s, %(body)s, %(turn_id)s, %(received_at)s)
        ON CONFLICT (id) DO NOTHING
        """,
        row,
    )


def insert_fact(conn: psycopg.Connection, row: dict) -> None:
    # Facts are never overwritten. If Dana has corrected one since, the seed must not undo it.
    conn.execute(
        """
        INSERT INTO facts (id, family_id, child_id, key, value, source_message_id, source_quote)
        VALUES (%(id)s, %(family_id)s, %(child_id)s, %(key)s, %(value)s,
                %(source_message_id)s, %(source_quote)s)
        ON CONFLICT DO NOTHING
        """,
        row,
    )


def upsert_provider(conn: psycopg.Connection, row: dict) -> None:
    conn.execute(
        """
        INSERT INTO providers (
            id, name, specialty, subspecialties, lat, lng, address, email, phone,
            accepted_plans, accepted_plans_verified_at,
            accepting_new, accepting_new_verified_at,
            next_opening_days, next_opening_verified_at, source)
        VALUES (
            %(id)s, %(name)s, %(specialty)s, %(subspecialties)s::text[], %(lat)s, %(lng)s,
            %(address)s, %(email)s, %(phone)s,
            %(accepted_plans)s::text[], %(accepted_plans_verified_at)s,
            %(accepting_new)s, %(accepting_new_verified_at)s,
            %(next_opening_days)s, %(next_opening_verified_at)s, %(source)s)
        ON CONFLICT (id) DO UPDATE SET
            name = EXCLUDED.name,
            specialty = EXCLUDED.specialty,
            subspecialties = EXCLUDED.subspecialties,
            lat = EXCLUDED.lat,
            lng = EXCLUDED.lng,
            address = EXCLUDED.address,
            email = EXCLUDED.email,
            phone = EXCLUDED.phone,
            accepted_plans = EXCLUDED.accepted_plans,
            accepted_plans_verified_at = EXCLUDED.accepted_plans_verified_at,
            accepting_new = EXCLUDED.accepting_new,
            accepting_new_verified_at = EXCLUDED.accepting_new_verified_at,
            next_opening_days = EXCLUDED.next_opening_days,
            next_opening_verified_at = EXCLUDED.next_opening_verified_at,
            source = EXCLUDED.source
        """,
        row,
    )


def upsert_provider_note(conn: psycopg.Connection, row: dict) -> None:
    conn.execute(
        """
        INSERT INTO provider_notes (id, provider_id, note, sentiment, created_at)
        VALUES (%(id)s, %(provider_id)s, %(note)s, %(sentiment)s, %(created_at)s)
        ON CONFLICT (id) DO UPDATE
            SET note = EXCLUDED.note, sentiment = EXCLUDED.sentiment, created_at = EXCLUDED.created_at
        """,
        row,
    )


def seed_summary(conn: psycopg.Connection, source: str, stale_before) -> dict:
    """Counts for the seed script to print, so gaps and stale rows are easy to eyeball."""
    row = conn.execute(
        """
        SELECT count(*),
               count(*) FILTER (WHERE accepted_plans IS NULL),
               count(*) FILTER (WHERE accepting_new IS NULL),
               count(*) FILTER (WHERE next_opening_days IS NULL),
               count(*) FILTER (WHERE accepted_plans_verified_at < %(d)s
                                   OR accepting_new_verified_at < %(d)s
                                   OR next_opening_verified_at < %(d)s)
        FROM providers WHERE source = %(source)s
        """,
        {"source": source, "d": stale_before},
    ).fetchone()
    notes = conn.execute(
        """
        SELECT count(*) FROM provider_notes n
        JOIN providers p ON p.id = n.provider_id WHERE p.source = %s
        """,
        (source,),
    ).fetchone()[0]
    by_specialty = dict(
        conn.execute(
            "SELECT specialty, count(*) FROM providers WHERE source = %s GROUP BY 1 ORDER BY 1",
            (source,),
        ).fetchall()
    )
    return {
        "providers": row[0],
        "plans_unknown": row[1],
        "accepting_unknown": row[2],
        "opening_unknown": row[3],
        "stale": row[4],
        "notes": notes,
        "by_specialty": by_specialty,
    }


def wipe(conn: psycopg.Connection) -> None:
    """Empty every table but keep the schema, so a demo or eval run can start clean."""
    conn.execute(
        """
        TRUNCATE checklists, followups, outbox, drafts, shortlists, care_request_events, care_requests,
                 provider_notes, providers, facts, messages, children, families
        """
    )
