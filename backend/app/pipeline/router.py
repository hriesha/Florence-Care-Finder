"""Router: read one turn, save what it said, and decide what Florence does next."""
import os
from datetime import date

import psycopg

from app.matching.preferences import Preferences, describe
from app.matching.rank import need_from_facts, rank, thread_text
from app.pipeline.burst import Turn
from app.pipeline.extract import CHILD_FACTS, Extraction, Extractor, verify
from app.store import care_requests, facts, families, messages
from app.store.providers import providers_by_specialty

ASK_SPECIALTY = ("What kind of specialist are you looking for? "
                 "I can search orthopedics, neurology, physical therapy and orthotics.")
ASK_MUST = "Is that a must, or just something you'd prefer?"
NOT_BUILT = "I can't do that part yet, but I've noted it."
FALLBACK = "I can help find a specialist. What are you looking for?"


def shortlist_link(request_id) -> str:
    return f"{os.environ.get('PUBLIC_URL', 'http://localhost:5173')}/shortlist/{request_id}"


def _context(known: dict, request: dict | None) -> dict:
    return {
        "facts_on_file": known,
        "current_search": None if not request else {
            "specialty": request["specialty"],
            "preferences": request["preferences"],
        },
    }


def _save_facts(conn, turn: Turn, child_id, ex: Extraction) -> None:
    for fact in ex.facts:
        facts.set_fact(
            conn, turn.family_id, child_id if fact.key in CHILD_FACTS else None,
            fact.key, fact.value.strip(), turn.source_of(fact.quote), fact.quote,
        )


def _search(conn, turn: Turn, request: dict, child_id, today: date) -> str:
    """Rank for this request, store the ranking as a new version, and word the reply."""
    prefs = Preferences.from_dict(request["preferences"])
    need = need_from_facts(facts.current_facts(conn, turn.family_id, child_id), request["specialty"])
    matches = rank(need, providers_by_specialty(conn, request["specialty"]), today, prefs=prefs)
    care_requests.save_shortlist(conn, request["id"], [
        {"provider_id": m.provider["id"], "score": m.score,
         "breakdown": [p.as_dict() for p in m.breakdown],
         "unknowns": {"unknowns": m.unknowns, "unconfirmed": m.unconfirmed}}
        for m in matches
    ])
    last = turn.messages[-1]["id"]
    care_requests.set_state(conn, request["id"], "shortlisted" if matches else "searching",
                            f"ranked {len(matches)} providers", last)
    return thread_text(matches, prefs, link=shortlist_link(request["id"]) if matches else None)


def handle_turn(conn: psycopg.Connection, turn: Turn, extract: Extractor, today: date) -> str:
    """Do everything one turn asks for and return Florence's reply. Also writes the reply to the thread."""
    kids = families.children(conn, turn.family_id)
    child_id = kids[0]["id"] if len(kids) == 1 else None
    known = facts.current_facts(conn, turn.family_id, child_id)
    request = care_requests.open_request(conn, turn.family_id)

    ex, _dropped = verify(extract(turn.text, _context(known, request)), turn.text)
    _save_facts(conn, turn, child_id, ex)
    last = turn.messages[-1]["id"]

    if ex.intent == "find_care" and (request is None or (ex.specialty and request["specialty"]
                                                         and ex.specialty != request["specialty"])):
        request = care_requests.create_request(conn, turn.family_id, child_id, turn.text, last)

    if ex.intent in ("find_care", "change_ranking"):
        if request is None:
            reply = FALLBACK
        else:
            specialty = ex.specialty or request["specialty"]
            old = Preferences.from_dict(request["preferences"])
            new = Preferences.from_dict(ex.preferences.model_dump()) if ex.preferences else old
            if specialty != request["specialty"] or new != old:
                care_requests.set_search(conn, request["id"], specialty, new.to_dict())
                request = {**request, "specialty": specialty, "preferences": new.to_dict()}
            if not specialty:
                reply = ASK_SPECIALTY
            elif ex.preference_unclear and not ex.preferences:
                reply = ASK_MUST
            else:
                reply = _search(conn, turn, request, child_id, today)
    elif ex.intent == "explain_ranking":
        reply = describe(Preferences.from_dict(request["preferences"]) if request else Preferences())
    elif ex.intent in ("pick", "approve", "not_now"):
        reply = NOT_BUILT
    else:
        reply = FALLBACK

    messages.add_message(conn, turn.family_id, "out", reply, turn_id=turn.id)
    return reply
