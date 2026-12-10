"""Burst buffer, extraction checks and routing, with a scripted extractor standing in for Claude."""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.pipeline import worker
from app.pipeline.burst import is_quiet, take_turn
from app.pipeline.extract import Extraction, PreferenceChange, QuotedFact, apply_changes, verify
from app.pipeline.router import ANYTIME, ASK_MUST, ASK_SPECIALTY, NOTED, SAY_AGAIN, UPDATED, handle_turn
from app.store import care_requests, facts, messages, seeding
from app.store.db import connect

TODAY = date(2026, 12, 10)
T0 = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)
PLAN = "Fernleaf Health PPO"


@pytest.fixture
def family(conn):
    """A fresh family like Dana's, so tests don't share a thread."""
    fid, cid = uuid.uuid4(), uuid.uuid4()
    seeding.upsert_family(conn, {"id": fid, "parent_name": "Dana",
                                 "phone": f"+1206555{uuid.uuid4().int % 10**6:06d}x",
                                 "tz": "America/Los_Angeles"})
    seeding.upsert_child(conn, {"id": cid, "family_id": fid, "first_name": "Sam"})
    mid = messages.add_message(conn, fid, "in", "signup", turn_id=uuid.uuid4(), received_at=T0 - timedelta(days=1))
    for key, value, child in [("diagnosis", "cerebral palsy with neuromuscular scoliosis", cid),
                              ("insurance_plan", PLAN, None), ("zip", "98115", None)]:
        facts.set_fact(conn, fid, child, key, value, mid, "signup")
    conn.commit()
    return {"id": fid, "child_id": cid}


def change(criterion, weight, quote, max_wait_days=None):
    return PreferenceChange(criterion=criterion, weight=weight, quote=quote, max_wait_days=max_wait_days)


def scripted(*extractions):
    """An extractor that returns these in order, and records what it was shown."""
    queue, seen = list(extractions), []

    def extract(text, context):
        seen.append((text, context))
        return queue.pop(0)
    extract.seen = seen
    return extract


def say(conn, family, *texts, at=T0):
    for i, text in enumerate(texts):
        messages.add_message(conn, family["id"], "in", text, received_at=at + timedelta(seconds=i))
    return take_turn(conn, family["id"], at + timedelta(seconds=60), 4)


ORTHO = dict(intent="find_care", specialty="pediatric orthopedics", specialty_quote="scoliosis doc")


# Burst buffer -----------------------------------------------------------

def test_burst_waits_for_a_pause():
    burst = [{"received_at": T0}, {"received_at": T0 + timedelta(seconds=3)}]
    assert not is_quiet(burst, T0 + timedelta(seconds=5), 4)      # 2s since the last text
    assert is_quiet(burst, T0 + timedelta(seconds=7), 4)
    assert not is_quiet([], T0, 4)


def test_five_texts_become_one_turn_and_are_claimed_once(conn, family):
    texts = ["hi", "need a scoliosis doc", "for sam", "takes our insurance", "soon pls"]
    for i, text in enumerate(texts):
        messages.add_message(conn, family["id"], "in", text, received_at=T0 + timedelta(seconds=i))
    assert take_turn(conn, family["id"], T0 + timedelta(seconds=6), 4) is None   # still typing
    turn = take_turn(conn, family["id"], T0 + timedelta(seconds=9), 4)
    assert turn.text == "\n".join(texts)
    assert len(turn.messages) == 5
    assert take_turn(conn, family["id"], T0 + timedelta(seconds=30), 4) is None  # nothing left to claim
    assert {m["turn_id"] for m in messages.thread(conn, family["id"])[1:]} == {turn.id}


# Quoted or missing, never guessed -----------------------------------------

def test_verify_drops_anything_not_quoted_from_the_texts():
    text = "need a scoliosis doc for sam\nwe moved to 98103"
    ex = Extraction(
        intent="find_care", specialty="pediatric orthopedics", specialty_quote="spine surgeon",
        facts=[QuotedFact(key="zip", value="98103", quote="we  moved to 98103"),       # spacing forgiven
               QuotedFact(key="insurance_plan", value="Tidewater Mutual Select", quote="we have Tidewater")],
        preference_changes=[change("insurance", "must", "has to take our plan"),
                            change("distance", "ignore", "we moved")],
    )
    clean, dropped = verify(ex, text)
    assert [f.key for f in clean.facts] == ["zip"]
    assert clean.specialty is None
    assert [c.criterion for c in clean.preference_changes] == ["distance"]
    assert dropped == ["fact insurance_plan", "specialty", "preference insurance"]


# Router -----------------------------------------------------------------

def test_find_care_ranks_saves_the_shortlist_and_replies_in_the_thread(conn, family):
    turn = say(conn, family, "need a scoliosis doc for sam", "takes our insurance")
    extract = scripted(Extraction(**ORTHO))
    reply = handle_turn(conn, turn, extract, TODAY)

    assert reply.startswith("Top picks:\n\n1. Mossgate Children's Bone & Spine\n   Lists neuromuscular scoliosis\n"
                            "   Don't know if they're taking new patients\n\n2. ")
    assert "\n\n2. " in reply and "\n\n3. " in reply and "\n\n4. " not in reply     # three, spaced out
    request = care_requests.open_request(conn, family["id"])
    assert request["state"] == "shortlisted" and request["specialty"] == "pediatric orthopedics"
    assert f"/shortlist.html?r={request['id']}" in reply
    shortlist = care_requests.current_shortlist(conn, request["id"])
    assert [row["rank"] for row in shortlist] == [1, 2, 3, 4, 5]
    assert shortlist[0]["breakdown"][0]["reason"]
    out = messages.thread(conn, family["id"])[-1]
    assert (out["direction"], out["body"], out["turn_id"]) == ("out", reply, turn.id)
    # The extractor saw the merged burst and what's on file.
    text, context = extract.seen[0]
    assert text == "need a scoliosis doc for sam\ntakes our insurance"
    assert context["facts_on_file"]["insurance_plan"] == PLAN


def test_no_specialty_gets_one_question_then_the_answer_continues_the_same_request(conn, family):
    reply = handle_turn(conn, say(conn, family, "sam needs a new doctor"),
                        scripted(Extraction(intent="find_care")), TODAY)
    assert reply == ASK_SPECIALTY
    first = care_requests.open_request(conn, family["id"])
    assert first["state"] == "searching"

    reply = handle_turn(conn, say(conn, family, "a scoliosis doc", at=T0 + timedelta(minutes=5)),
                        scripted(Extraction(**ORTHO)), TODAY)
    assert reply.startswith("Top picks:")
    assert care_requests.open_request(conn, family["id"])["id"] == first["id"]


def test_a_stated_must_reranks_as_a_new_version_and_is_confirmed_not_asked_again(conn, family):
    handle_turn(conn, say(conn, family, "need a scoliosis doc"), scripted(Extraction(**ORTHO)), TODAY)
    request = care_requests.open_request(conn, family["id"])

    turn = say(conn, family, "has to treat his condition", "i dont care how far", at=T0 + timedelta(minutes=5))
    changes = [change("condition", "must", "has to treat his condition"),
               change("distance", "ignore", "i dont care how far")]
    extract = scripted(Extraction(intent="change_ranking", preference_changes=changes))
    reply = handle_turn(conn, turn, extract, TODAY)

    assert "Ranked your way (must: treats the condition; not counting how close they are)." in reply
    after = care_requests.open_request(conn, family["id"])
    assert after["id"] == request["id"]
    assert after["preferences"]["must"] == ["condition"]
    shortlist = care_requests.current_shortlist(conn, request["id"])
    assert shortlist[0]["version"] == 2
    assert all(part["max"] == 0 for row in shortlist for part in row["breakdown"]
               if part["criterion"] == "distance")
    assert extract.seen[0][1]["current_search"]["specialty"] == "pediatric orthopedics"


def test_unclear_preference_gets_asked_about_instead_of_guessed(conn, family):
    handle_turn(conn, say(conn, family, "need a scoliosis doc"), scripted(Extraction(**ORTHO)), TODAY)
    reply = handle_turn(conn, say(conn, family, "closer would be good i guess", at=T0 + timedelta(minutes=5)),
                        scripted(Extraction(intent="change_ranking", preference_unclear=True)), TODAY)
    assert reply == ASK_MUST


def test_an_unclear_aside_never_holds_up_a_new_search(conn, family):
    reply = handle_turn(conn, say(conn, family, "need a scoliosis doc asap"),
                        scripted(Extraction(**ORTHO, preference_unclear=True)), TODAY)
    assert reply.startswith("Top picks:")


def test_a_corrected_fact_supersedes_the_old_one_and_points_at_its_text(conn, family):
    turn = say(conn, family, "need a scoliosis doc", "oh and we're in 98103 now")
    ex = Extraction(**ORTHO, facts=[QuotedFact(key="zip", value="98103", quote="we're in 98103 now")])
    handle_turn(conn, turn, scripted(ex), TODAY)

    assert facts.current_facts(conn, family["id"], family["child_id"])["zip"] == "98103"
    rows = conn.execute(
        "SELECT value, superseded_by IS NULL, source_message_id, source_quote FROM facts "
        "WHERE family_id = %s AND key = 'zip' ORDER BY created_at", (family["id"],)).fetchall()
    assert [(r[0], r[1]) for r in rows] == [("98115", False), ("98103", True)]
    assert rows[1][2] == turn.messages[1]["id"]          # the second text, where she said it
    assert rows[1][3] == "we're in 98103 now"


def test_a_made_up_fact_never_reaches_the_database(conn, family):
    turn = say(conn, family, "need a scoliosis doc")
    ex = Extraction(**ORTHO, facts=[QuotedFact(key="insurance_plan", value="Tidewater Mutual Select",
                                               quote="we switched to Tidewater")])
    handle_turn(conn, turn, scripted(ex), TODAY)
    assert facts.current_facts(conn, family["id"], family["child_id"])["insurance_plan"] == PLAN


def test_a_new_fact_mid_search_reranks_without_being_asked(conn, family):
    handle_turn(conn, say(conn, family, "need a scoliosis doc"), scripted(Extraction(**ORTHO)), TODAY)
    turn = say(conn, family, "we switched to Tidewater Mutual Select", at=T0 + timedelta(minutes=5))
    ex = Extraction(intent="other", facts=[QuotedFact(key="insurance_plan", value="Tidewater Mutual Select",
                                                      quote="switched to Tidewater Mutual Select")])
    reply = handle_turn(conn, turn, scripted(ex), TODAY)
    assert reply.startswith(UPDATED)
    request = care_requests.open_request(conn, family["id"])
    assert care_requests.current_shortlist(conn, request["id"])[0]["version"] == 2


def test_a_fact_with_no_search_is_noted_and_thanks_gets_a_short_reply(conn, family):
    ex = Extraction(intent="other", facts=[QuotedFact(key="zip", value="98103", quote="in 98103 now")])
    assert handle_turn(conn, say(conn, family, "we're in 98103 now"), scripted(ex), TODAY) == NOTED
    assert handle_turn(conn, say(conn, family, "thx", at=T0 + timedelta(minutes=5)),
                       scripted(Extraction(intent="smalltalk")), TODAY) == ANYTIME


def test_changes_merge_into_what_she_already_asked_for():
    current = {"must": ["condition"], "ignore": ["distance"], "more": [], "less": [], "max_wait_days": None}
    merged = apply_changes(current, [
        change("accepting_new", "must", "x"),
        change("wait", "must", "x", max_wait_days=1),
        change("distance", "more", "x"),                # she changed her mind about distance
    ])
    assert merged == {"must": ["condition", "accepting_new"], "ignore": [], "more": ["distance"],
                      "less": [], "max_wait_days": 1}
    # Taking it back, and musts Florence can't enforce yet.
    merged = apply_changes(merged, [change("wait", "normal", "x"), change("distance", "must", "x"),
                                    change("condition", "normal", "x")])
    assert merged == {"must": ["accepting_new"], "ignore": [], "more": ["distance"], "less": [],
                      "max_wait_days": None}
    assert apply_changes({}, [change("wait", "must", "x")])["more"] == ["wait"]   # no number, so not a hard rule


def test_a_value_that_cannot_be_right_is_asked_for_again_not_repaired(conn, family):
    reply = handle_turn(conn, say(conn, family, "zip is 9815"),
                        scripted(Extraction(intent="other", unclear_fact="zip")), TODAY)
    assert reply == SAY_AGAIN["zip"]
    assert facts.current_facts(conn, family["id"], family["child_id"])["zip"] == "98115"     # unchanged


def test_extractor_is_shown_the_plan_names_florence_knows(conn, family):
    extract = scripted(Extraction(intent="smalltalk"))
    handle_turn(conn, say(conn, family, "hi"), extract, TODAY)
    assert "Fernleaf Health PPO" in extract.seen[0][1]["known_plan_names"]


def test_asking_how_florence_ranks_gets_the_full_picture(conn, family):
    reply = handle_turn(conn, say(conn, family, "how do you decide who's first?"),
                        scripted(Extraction(intent="explain_ranking")), TODAY)
    assert "Here's how I rank, most important first:" in reply


# Worker -----------------------------------------------------------------

@pytest.fixture
def no_other_bursts(conn):
    """The worker looks at every family, so close any texts other tests left unanswered."""
    for family_id in messages.families_with_open_bursts(conn):
        burst = messages.open_burst(conn, family_id)
        messages.close_burst(conn, [m["id"] for m in burst], uuid.uuid4())
    conn.commit()


def test_worker_answers_quiet_bursts_and_leaves_fresh_ones(conn, no_other_bursts, family):
    messages.add_message(conn, family["id"], "in", "need a scoliosis doc", received_at=T0)
    conn.commit()
    extract = scripted(Extraction(**ORTHO))
    assert worker.tick(extract, now=T0 + timedelta(seconds=2), quiet=4) == 0
    assert worker.tick(extract, now=T0 + timedelta(seconds=5), quiet=4) == 1
    assert worker.tick(extract, now=T0 + timedelta(seconds=9), quiet=4) == 0
    with connect() as c:
        assert messages.thread(c, family["id"])[-1]["body"].startswith("Top picks:")


def test_worker_apologises_once_when_extraction_fails(conn, no_other_bursts, family):
    messages.add_message(conn, family["id"], "in", "need a scoliosis doc", received_at=T0)
    conn.commit()

    def broken(text, context):
        raise RuntimeError("no api key")

    assert worker.tick(broken, now=T0 + timedelta(seconds=5), quiet=4) == 1
    assert worker.tick(broken, now=T0 + timedelta(seconds=9), quiet=4) == 0      # not retried forever
    with connect() as c:
        thread = messages.thread(c, family["id"])
        assert thread[-1]["body"] == worker.SORRY
        assert care_requests.open_request(c, family["id"]) is None             # nothing half-done


def test_a_missing_key_gets_a_plain_setup_message_not_a_vague_apology(conn, family, no_other_bursts):
    messages.add_message(conn, family["id"], "in", "need a doc", received_at=T0)
    conn.commit()

    def no_key(text, context):
        raise worker.MissingKey()
    assert worker.tick(no_key, now=T0 + timedelta(seconds=9), quiet=4) == 1
    with connect() as c:
        assert messages.thread(c, family["id"])[-1]["body"] == worker.NO_KEY
    assert worker.setup_problem == "ANTHROPIC_API_KEY isn't set"
    worker.setup_problem = None
