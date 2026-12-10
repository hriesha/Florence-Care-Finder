"""Router: read one turn, save what it said, and decide what Florence does next."""
import os
from datetime import date, datetime, timezone

import psycopg

from app.matching.preferences import Preferences, describe
from app.matching.rank import need_from_facts, rank, thread_text
from app.pipeline.burst import Turn
from app.pipeline.extract import CHILD_FACTS, Extraction, Extractor, apply_changes, verify
from app.care import checklist, research
from app.care import service as care
from app.store import care_requests, drafts, facts, families, messages
from app.store.providers import known_plans, providers_by_specialty

ASK_SPECIALTY = ("What kind of specialist are you looking for? "
                 "I can search orthopedics, neurology, physical therapy and orthotics.")
ASK_MUST = "Is that a must, or just something you'd prefer?"
NOTED = "Got it, I've noted that."
SAY_AGAIN = {
    "zip": "That zip doesn't look like five digits. Can you send it again?",
    "age": "I didn't catch the age. Can you send it again?",
}
SAY_AGAIN_DEFAULT = "I didn't catch that last detail. Can you send it again?"
UPDATED = "Got it, I've updated that and re-checked the list."
ANYTIME = "Anytime. I'm here when you need me."
NOTHING_OPEN = "There's nothing open right now. Tell me what you're looking for and I'll start."
FALLBACK = "I can help find a specialist. What are you looking for?"


def shortlist_link(request_id) -> str:
    return f"{os.environ.get('PUBLIC_URL', 'http://localhost:5173')}/shortlist.html?r={request_id}"


def _context(conn, family_id, known: dict, request: dict | None, today: date) -> dict:
    plans = known_plans(conn)
    said = messages.last_out(conn, family_id)
    if not request:
        return {"today": f"{today:%A} {today}", "facts_on_file": known, "current_search": None, "known_plan_names": plans,
                "florence_last_text": said}
    draft = drafts.latest_draft(conn, request["id"])
    return {
        "today": f"{today:%A} {today}",
        "florence_last_text": said,
        "facts_on_file": known,
        "known_plan_names": plans,
        "current_search": {
            "specialty": request["specialty"],
            "preferences": request["preferences"],
            "state": request["state"],
        },
        "options_shown": [{"option": row["rank"], "name": row["name"]}
                          for row in care_requests.current_shortlist(conn, request["id"])],
        "draft_waiting_for_yes": bool(draft and draft["sent_at"] is None),
    }


def _save_facts(conn, turn: Turn, child_id, ex: Extraction) -> bool:
    """Returns True if anything Florence knows changed."""
    changed = False
    for fact in ex.facts:
        changed |= facts.set_fact(
            conn, turn.family_id, child_id if fact.key in CHILD_FACTS else None,
            fact.key, fact.value.strip(), turn.source_of(fact.quote), fact.quote,
        )
    return changed


def _search(conn, turn: Turn, request: dict, child_id, today: date) -> str:
    """Rank for this request, store the ranking as a new version, and word the reply."""
    prefs = Preferences.from_dict(request["preferences"])
    known = facts.current_facts(conn, turn.family_id, child_id)
    need = need_from_facts(known, request["specialty"])
    prior = research.prior_provider(conn, known)
    matches = rank(need, providers_by_specialty(conn, request["specialty"]), today, prefs=prefs, prior=prior)
    care_requests.save_shortlist(conn, request["id"], [
        {"provider_id": m.provider["id"], "score": m.score,
         "breakdown": [p.as_dict() for p in m.breakdown],
         "unknowns": {"unknowns": m.unknowns, "unconfirmed": m.unconfirmed,
                      "like_prior": {"name": prior["name"], "shared": m.like_prior} if m.like_prior else None}}
        for m in matches
    ])
    last = turn.messages[-1]["id"]
    care_requests.set_state(conn, request["id"], "shortlisted" if matches else "searching",
                            f"ranked {len(matches)} providers", last)
    return thread_text(matches, prefs, link=shortlist_link(request["id"]) if matches else None, prior=prior)


def handle_turn(conn: psycopg.Connection, turn: Turn, extract: Extractor, today: date,
                now: datetime | None = None) -> str:
    """Do everything one turn asks for and return Florence's reply. Also writes the reply to the thread."""
    kids = families.children(conn, turn.family_id)
    child_id = kids[0]["id"] if len(kids) == 1 else None
    known = facts.current_facts(conn, turn.family_id, child_id)
    request = care_requests.open_request(conn, turn.family_id)

    now = now or datetime.now(timezone.utc)
    ex, _dropped = verify(extract(turn.text, _context(conn, turn.family_id, known, request, today)), turn.text)
    learned = _save_facts(conn, turn, child_id, ex)
    last = turn.messages[-1]["id"]

    # "Yes" to Florence's offer, or "find someone" with no specialty named: if she has told us
    # who the child saw before, start with that kind of specialist instead of asking.
    starting = ex.intent in ("approve", "find_care") and request is None and not ex.specialty
    prior = research.prior_provider(conn, facts.current_facts(conn, turn.family_id, child_id)) if starting else None
    lead = ""
    if prior:
        ex = ex.model_copy(update={"intent": "find_care", "specialty": prior["specialty"]})
        lead = f"Starting with {prior['specialty']}, since that's what {prior['name']} was.\n\n"

    if ex.intent == "find_care" and (request is None or (ex.specialty and request["specialty"]
                                                         and ex.specialty != request["specialty"])):
        request = care_requests.create_request(conn, turn.family_id, child_id, turn.text, last)

    if ex.intent in ("find_care", "change_ranking"):
        if request is None:
            reply = FALLBACK
        else:
            specialty = ex.specialty or request["specialty"]
            old = Preferences.from_dict(request["preferences"])
            new = Preferences.from_dict(apply_changes(request["preferences"], ex.preference_changes))
            if specialty != request["specialty"] or new != old:
                care_requests.set_search(conn, request["id"], specialty, new.to_dict())
                request = {**request, "specialty": specialty, "preferences": new.to_dict()}
            if not specialty:
                reply = ASK_SPECIALTY
            elif ex.intent == "change_ranking" and ex.preference_unclear and not ex.preference_changes:
                # Only worth a question when ranking is all she wrote about. A new search goes
                # ahead; its reply already asks what matters to her.
                reply = ASK_MUST
            else:
                reply = lead + _search(conn, turn, request, child_id, today)
    elif ex.intent == "make_checklist":
        reply = checklist.create(conn, turn.family_id, child_id, last)
    elif ex.intent == "explain_ranking":
        reply = describe(Preferences.from_dict(request["preferences"]) if request else Preferences())
    elif ex.intent in ("pick", "approve", "edit_draft", "not_now", "office_promised") and request is None:
        reply = NOTHING_OPEN
    elif ex.intent == "pick":
        reply = care.pick(conn, request, ex.pick_option, last)
    elif ex.intent == "approve":
        reply = care.approve(conn, request, last, now)
    elif ex.intent == "edit_draft":
        write = getattr(extract, "rewrite", None)
        if ex.edit_note:
            reply = care.add_note(conn, request, ex.edit_note, last)
        elif ex.rewrite_request and write:
            reply = care.rewrite(conn, request, ex.rewrite_request, last, write)
        else:
            reply = care.revise(conn, request, last)
    elif ex.intent == "office_promised":
        reply = care.office_promised(conn, request, ex.office_promised_by, last, now or datetime.now(timezone.utc))
    elif ex.intent == "not_now":
        reply = care.park(conn, request, last)
    elif learned and request and request["specialty"]:
        # A new plan or zip changes who fits, so the list she has is out of date.
        reply = UPDATED + "\n\n" + _search(conn, turn, request, child_id, today)
    elif learned and any(f.key in ("prior_provider", "moved_from", "diagnosis") for f in ex.facts) \
            and care_requests.count_requests(conn, turn.family_id) == 0:
        # She's just given her background. Look into it and offer the next step.
        family = families.get_family(conn, turn.family_id)
        known = facts.current_facts(conn, turn.family_id, child_id)
        reply = research.offer_text(family["parent_name"], kids[0]["first_name"] if len(kids) == 1 else None,
                                    known, research.prior_provider(conn, known))
    elif learned:
        reply = NOTED
    elif request and request["state"] == "drafted":
        # Small talk or something unclear while a draft waits: don't guess, don't send, and
        # don't let the draft get forgotten.
        reply = care.STILL_WAITING
    elif ex.intent == "smalltalk":
        reply = ANYTIME
    elif request and request["state"] == "shortlisted":
        # Unclear text while options are showing: point back at them, don't start over.
        reply = care.which_one(conn, request, care.STILL_HERE)
    else:
        reply = FALLBACK

    if ex.unclear_fact and not any(f.key == ex.unclear_fact for f in ex.facts):
        ask = SAY_AGAIN.get(ex.unclear_fact, SAY_AGAIN_DEFAULT)
        reply = ask if reply in (FALLBACK, NOTED) else f"{reply}\n{ask}"

    messages.add_message(conn, turn.family_id, "out", reply, turn_id=turn.id)
    return reply
