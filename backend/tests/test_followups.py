"""Drafts, approvals, the outbox and follow-ups: nothing goes out without a yes, and nothing goes twice."""
from datetime import date, datetime, time, timedelta, timezone

from fastapi.testclient import TestClient

from app.care import drafts as wording
from app.care import service as care
from app.followups import worker
from app.followups.schedule import in_quiet_hours, nudge_due, nudge_on, quiet_ends
from app.main import app
from app.pipeline.extract import Extraction
from app.pipeline.router import NOTHING_OPEN, handle_turn
from app.store import care_requests, drafts, followups, messages
from app.store.db import connect
from test_pipeline import ORTHO, T0, TODAY, family, say, scripted  # noqa: F401

LA = "America/Los_Angeles"
MONDAY_10AM = datetime(2026, 12, 14, 18, 0, tzinfo=timezone.utc)      # 10:00 in Seattle
client = TestClient(app)


def turn(conn, fam, text, extraction, minutes, now=T0):
    """Dana sends one text `minutes` after T0 and Florence answers it."""
    return handle_turn(conn, say(conn, fam, text, at=T0 + timedelta(minutes=minutes)),
                       scripted(extraction), TODAY, now)


def sent_request(conn, fam):
    """Walk a family to 'awaiting_reply': search, pick the top option, say yes. Sent Thursday 10am."""
    turn(conn, fam, "need a scoliosis doc", Extraction(**ORTHO), 0)
    turn(conn, fam, "the first one", Extraction(intent="pick", pick_option=1, pick_quote="the first one"), 1)
    reply = turn(conn, fam, "yes send it", Extraction(intent="approve"), 2)
    conn.commit()
    return care_requests.open_request(conn, fam["id"]), reply


def last_out(conn, fam):
    return [m for m in messages.thread(conn, fam["id"]) if m["direction"] == "out"][-1]["body"]


# Scheduling -------------------------------------------------------------

def test_check_in_is_three_days_on_at_10am_local_and_skips_the_weekend():
    due, local_day = nudge_due(T0, LA)                    # sent Thursday Dec 10
    assert local_day == date(2026, 12, 14)                # Sunday rolls to Monday
    assert due == MONDAY_10AM


def test_check_in_time_follows_the_clock_change():
    # Sent Thursday before US clocks go forward (Sunday Mar 14, 2027); due the Monday after.
    due, local_day = nudge_due(datetime(2027, 3, 11, 18, 0, tzinfo=timezone.utc), LA)
    assert local_day == date(2027, 3, 15)
    assert due == datetime(2027, 3, 15, 17, 0, tzinfo=timezone.utc)    # still 10:00 local, now UTC-7


def test_quiet_hours_wrap_midnight():
    start, end = time(21, 0), time(8, 0)
    assert in_quiet_hours(time(23, 0), start, end) and in_quiet_hours(time(7, 59), start, end)
    assert not in_quiet_hours(time(8, 0), start, end) and not in_quiet_hours(time(20, 59), start, end)
    late = datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc)           # 23:00 Monday in Seattle
    assert quiet_ends(late, LA, end) == datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc)


# Draft wording ------------------------------------------------------------

def test_draft_uses_only_facts_on_file_and_cites_them():
    facts = {"age": {"id": "a", "value": "7"}, "diagnosis": {"id": "d", "value": "cerebral palsy"},
             "zip": {"id": "z", "value": "98115"}}
    draft = wording.request_draft("Dana", "Sam", "pediatric orthopedics", facts)
    assert "Diagnosis: cerebral palsy" in draft["body"] and "Sam (age 7)" in draft["body"]
    assert "Insurance" not in draft["body"]               # no plan on file, so no line, not a guess
    assert draft["fact_ids"] == ["a", "d", "z"]


# Approval and sending -----------------------------------------------------

def test_picking_writes_a_draft_and_sends_nothing(conn, family):
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 0)
    reply = turn(conn, family, "the first one", Extraction(intent="pick", pick_option=1, pick_quote="the first one"), 1)
    request = care_requests.open_request(conn, family["id"])
    assert request["state"] == "drafted"
    assert "Here's what I'd send to Mossgate Children's Bone & Spine" in reply and "Send it?" in reply
    draft = drafts.latest_draft(conn, request["id"])
    assert draft["version"] == 1 and draft["approved_at"] is None
    assert "Insurance: Fernleaf Health PPO" in draft["body"]
    assert len(draft["fact_ids"]) == 3
    assert drafts.outbox(conn, request["id"]) == []
    assert not drafts.send(conn, draft["id"])              # the store itself refuses an unapproved draft


def test_an_edit_makes_a_new_version_and_yes_approves_only_that_one(conn, family):
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 0)
    turn(conn, family, "the first one", Extraction(intent="pick", pick_option=1, pick_quote="the first one"), 1)
    reply = turn(conn, family, "add that he uses a wheelchair",
                 Extraction(intent="edit_draft", edit_note="he uses a wheelchair"), 2)
    assert "new version" in reply and "Send this one?" in reply
    request = care_requests.open_request(conn, family["id"])
    assert drafts.outbox(conn, request["id"]) == []        # the edit did not send anything

    reply = turn(conn, family, "yes", Extraction(intent="approve"), 3)
    assert reply.startswith("Sent to Mossgate Children's Bone & Spine.\n\nIf they haven't answered by Monday, Dec 14")
    rows = conn.execute("SELECT version, approved_at IS NOT NULL, body FROM drafts "
                        "WHERE care_request_id = %s ORDER BY version", (request["id"],)).fetchall()
    assert [(r[0], r[1]) for r in rows] == [(1, False), (2, True)]
    assert "Note from Dana: he uses a wheelchair" in rows[1][2]
    assert [(o["version"], o["kind"]) for o in drafts.outbox(conn, request["id"])] == [(2, "request")]


def test_change_it_gets_one_reworded_version_then_a_question(conn, family):
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 0)
    turn(conn, family, "the first one", Extraction(intent="pick", pick_option=1, pick_quote="the first one"), 1)
    turn(conn, family, "add that he uses a wheelchair",
         Extraction(intent="edit_draft", edit_note="he uses a wheelchair"), 2)
    request = care_requests.open_request(conn, family["id"])
    before = drafts.latest_draft(conn, request["id"])

    reply = turn(conn, family, "change it", Extraction(intent="edit_draft"), 3)
    assert reply.startswith("Here's a shorter version") and "Send this one?" in reply
    shorter = drafts.latest_draft(conn, request["id"])
    assert (shorter["version"], shorter["made_by"], shorter["approved_at"]) == (3, "florence", None)
    assert len(shorter["body"]) < len(before["body"])
    assert shorter["fact_ids"] == before["fact_ids"]                    # same facts, nothing new
    assert "Note from Dana: he uses a wheelchair" in shorter["body"]    # her note survives
    for line in ("Diagnosis: cerebral palsy with neuromuscular scoliosis", "Insurance: Fernleaf Health PPO"):
        assert line in shorter["body"]

    assert turn(conn, family, "still no", Extraction(intent="edit_draft"), 4) == care.CHANGE_HOW
    assert drafts.latest_draft(conn, request["id"])["version"] == 3     # no third guess
    assert drafts.outbox(conn, request["id"]) == []                     # and nothing was sent


def test_an_unclear_text_while_a_draft_waits_sends_nothing(conn, family):
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 0)
    turn(conn, family, "the first one", Extraction(intent="pick", pick_option=1, pick_quote="the first one"), 1)
    assert turn(conn, family, "is it raining there", Extraction(intent="other"), 2) == care.STILL_WAITING
    assert turn(conn, family, "lol ok", Extraction(intent="smalltalk"), 3) == care.STILL_WAITING
    assert drafts.outbox(conn, care_requests.open_request(conn, family["id"])["id"]) == []


def test_a_second_yes_sends_nothing_more(conn, family):
    request, _ = sent_request(conn, family)
    assert request["state"] == "awaiting_reply"
    assert turn(conn, family, "yes", Extraction(intent="approve"), 5) == care.NOTHING_TO_SEND
    assert len(drafts.outbox(conn, request["id"])) == 1


def test_yes_with_nothing_open_does_nothing(conn, family):
    assert turn(conn, family, "yes", Extraction(intent="approve"), 0) == NOTHING_OPEN


def test_a_made_up_pick_is_asked_about_not_acted_on(conn, family):
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 0)
    reply = turn(conn, family, "ok", Extraction(intent="pick", pick_option=2, pick_quote="the second one"), 1)
    assert reply.startswith("I can ask an office for an appointment. Which one?\n\n"
                            "1. Mossgate Children's Bone & Spine (my top pick)\n2. ")
    assert "/shortlist.html?r=" in reply and reply.endswith("Nothing goes out until you've read it and said yes.")
    assert care_requests.open_request(conn, family["id"])["state"] == "shortlisted"


# Follow-ups -------------------------------------------------------------

def test_follow_up_fires_once_when_due_and_never_again(conn, family):
    request, _ = sent_request(conn, family)
    [pending] = followups.for_request(conn, request["id"])
    assert (pending["kind"], pending["status"], pending["due_at"]) == ("nudge_parent", "pending", MONDAY_10AM)

    worker.tick(MONDAY_10AM - timedelta(minutes=1))
    assert followups.for_request(conn, request["id"])[0]["status"] == "pending"

    before = len(messages.thread(conn, family["id"]))
    worker.tick(MONDAY_10AM)
    worker.tick(MONDAY_10AM + timedelta(minutes=1))
    worker.tick(MONDAY_10AM + timedelta(days=3))
    conn.commit()
    thread = messages.thread(conn, family["id"])
    assert len(thread) == before + 1
    assert "hasn't answered the request I sent Thursday, Dec 10" in thread[-1]["body"]
    assert followups.for_request(conn, request["id"])[0]["status"] == "fired"
    draft = drafts.latest_draft(conn, request["id"])
    assert draft["kind"] == "follow_up" and draft["approved_at"] is None
    assert len(drafts.outbox(conn, request["id"])) == 1    # the check-in asked; it didn't send


def test_worker_that_dies_after_claiming_delays_the_check_in_but_never_doubles_it(conn, family):
    request, _ = sent_request(conn, family)
    with connect() as c:                                    # a worker claims the row, then crashes
        assert followups.claim_due(c, MONDAY_10AM, worker.RECLAIM_AFTER)
    before = len(messages.thread(conn, family["id"]))

    worker.tick(MONDAY_10AM + timedelta(minutes=2))         # too soon to assume it died
    conn.commit()
    assert len(messages.thread(conn, family["id"])) == before
    worker.tick(MONDAY_10AM + timedelta(minutes=6))         # reclaimed
    worker.tick(MONDAY_10AM + timedelta(minutes=12))
    conn.commit()
    assert len(messages.thread(conn, family["id"])) == before + 1


def test_no_check_in_during_quiet_hours(conn, family):
    request, _ = sent_request(conn, family)
    late = datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc)            # 23:00 Monday in Seattle
    before = len(messages.thread(conn, family["id"]))
    worker.tick(late)
    conn.commit()
    [row] = followups.for_request(conn, request["id"])
    assert row["status"] == "pending"
    assert row["due_at"] == datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc)   # 08:00 Tuesday
    assert len(messages.thread(conn, family["id"])) == before
    worker.tick(row["due_at"])
    conn.commit()
    assert len(messages.thread(conn, family["id"])) == before + 1


def test_yes_to_the_check_in_sends_one_follow_up_and_schedules_no_more(conn, family):
    request, _ = sent_request(conn, family)
    worker.tick(MONDAY_10AM)
    conn.commit()
    reply = turn(conn, family, "yes pls", Extraction(intent="approve"), 60 * 24 * 4, now=MONDAY_10AM + timedelta(hours=1))
    assert reply.startswith("Sent the follow-up to Mossgate")
    assert [o["kind"] for o in drafts.outbox(conn, request["id"])] == ["request", "follow_up"]
    rows = followups.for_request(conn, request["id"])
    assert sorted((r["kind"], r["status"]) for r in rows) == [("chase_office", "fired"), ("nudge_parent", "fired")]
    conn.commit()
    before = len(messages.thread(conn, family["id"]))
    worker.tick(MONDAY_10AM + timedelta(days=30))
    conn.commit()
    assert len(messages.thread(conn, family["id"])) == before      # nothing left to fire
    assert turn(conn, family, "yes", Extraction(intent="approve"), 60 * 24 * 5) == care.NOTHING_TO_SEND


def test_office_reply_tells_dana_and_cancels_the_check_in(conn, family):
    request, _ = sent_request(conn, family)
    r = client.post(f"/care-requests/{request['id']}/office-reply",
                    json={"body": "We can see Sam on Dec 18 at 2pm.", "outcome": "booked"})
    assert r.status_code == 200
    assert last_out(conn, family) == ('Mossgate Children\'s Bone & Spine replied: "We can see Sam on Dec 18 at 2pm."\n'
                                      "I've marked this as booked.")
    assert care_requests.get_request(conn, request["id"])["state"] == "booked"
    assert followups.for_request(conn, request["id"])[0]["status"] == "cancelled"
    before = len(messages.thread(conn, family["id"]))
    worker.tick(MONDAY_10AM)
    conn.commit()
    assert len(messages.thread(conn, family["id"])) == before
    again = client.post(f"/care-requests/{request['id']}/office-reply", json={"body": "hello?"})
    assert again.status_code == 409


def test_not_now_parks_the_request_and_stops_nudges(conn, family):
    request, _ = sent_request(conn, family)
    assert turn(conn, family, "not now", Extraction(intent="not_now"), 5) == care.PARKED
    conn.commit()
    assert care_requests.get_request(conn, request["id"])["state"] == "parked"
    assert followups.for_request(conn, request["id"])[0]["status"] == "cancelled"
    before = len(messages.thread(conn, family["id"]))
    worker.tick(MONDAY_10AM)
    conn.commit()
    assert len(messages.thread(conn, family["id"])) == before


def test_care_request_page_data(conn, family):
    request, _ = sent_request(conn, family)
    data = client.get(f"/care-requests/{request['id']}").json()
    assert data["request"]["state"] == "awaiting_reply"
    assert data["provider"]["name"] == "Mossgate Children's Bone & Spine"
    assert len(data["shortlist"]) == 5 and data["shortlist"][0]["breakdown"]
    assert data["draft"]["sent_at"] and data["outbox"][0]["status"] == "sent"
    assert [e["to_state"] for e in data["events"]] == [
        "searching", "shortlisted", "drafted", "approved", "sent", "awaiting_reply"]
    assert any(f["parent_name"] == "Dana" for f in client.get("/families").json())


# Rewording a draft the way she asks ---------------------------------------------

AS_HER = "send it as though i wrote it"


def drafted(conn, family, write):
    """A draft waiting for Dana's yes, and an extractor that can reword it with `write`."""
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 0)
    turn(conn, family, "first one", Extraction(intent="pick", pick_option=1, pick_quote="first one"), 1)
    extract = scripted(Extraction(intent="edit_draft", rewrite_request=AS_HER))
    extract.rewrite = write
    return handle_turn(conn, say(conn, family, f"no {AS_HER}", at=T0 + timedelta(minutes=2)), extract, TODAY)


def test_send_it_as_me_is_reworded_not_shortened_and_still_needs_a_yes(conn, family):
    def write(body, instruction, parent, facts):
        assert instruction == AS_HER and parent == "Dana" and "assistant" in body
        return ("Hi,\n\nI'm Dana, and I'm looking for a new patient appointment in pediatric orthopedics "
                "for my son Sam. He has cerebral palsy with neuromuscular scoliosis. We have "
                "Fernleaf Health PPO and live in 98115.\n\nCould you tell me your next opening, whether "
                "you take our plan, and what you need from us?\n\nThank you,\nDana")

    reply = drafted(conn, family, write)
    assert reply.startswith("Done. Here's the new version:")
    request = care_requests.open_request(conn, family["id"])
    draft = drafts.latest_draft(conn, request["id"])
    assert draft["version"] == 2 and draft["body"].endswith("Thank you,\nDana") and "assistant" not in draft["body"]
    assert drafts.outbox(conn, request["id"]) == []             # reworded, not sent
    turn(conn, family, "yes", Extraction(intent="approve"), 3)
    assert len(drafts.outbox(conn, request["id"])) == 1
    sent = drafts.latest_draft(conn, request["id"])
    assert sent["version"] == 2 and sent["sent_at"] is not None      # her version is the one that went


def test_a_rewording_that_drops_or_invents_a_detail_is_thrown_away(conn, family):
    for bad in ("Hi, I need an appointment for Sam, who is 7.\n\nDana",          # lost diagnosis, plan, zip
                None):
        def write(body, instruction, parent, facts, bad=bad):
            return bad or body.replace("Hello,", "Hello, Sam has been in pain for 3 weeks.")
        reply = drafted(conn, family, write)
        assert reply == care.CANT_REWRITE
        request = care_requests.open_request(conn, family["id"])
        assert drafts.latest_draft(conn, request["id"])["version"] == 1      # the draft she read is untouched
        care_requests.set_state(conn, request["id"], "closed", "test done")


def test_asked_to_reword_with_no_writer_falls_back_to_the_shorter_version(conn, family):
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 0)
    turn(conn, family, "first one", Extraction(intent="pick", pick_option=1, pick_quote="first one"), 1)
    reply = turn(conn, family, f"no {AS_HER}", Extraction(intent="edit_draft", rewrite_request=AS_HER), 2)
    assert "shorter version" in reply


# "They said they'd call back by Friday" ------------------------------------------

BY_FRIDAY = "they said they'd call back by friday"


def test_a_day_the_office_promised_moves_the_check_in_to_that_afternoon(conn, family):
    sent_request(conn, family)
    request = care_requests.latest_request(conn, family["id"])
    reply = turn(conn, family, BY_FRIDAY, Extraction(intent="office_promised", office_promised_by=date(2026, 12, 11),
                                                     office_promised_quote=BY_FRIDAY), 10)
    blocks = reply.split("\n\n")
    assert blocks[0] == "Got it, they said by Friday, Dec 11."
    assert blocks[1] == "I'll check in with you Friday afternoon to see if they called."     # that day, not Monday
    # And something to do meanwhile: the next office on her list, with a number to call.
    assert blocks[2] == "While you wait, your next best option:"
    name, *rest = blocks[3].split("\n")
    assert name != "Mossgate Children's Bone & Spine" and rest[-1].startswith("Call: +1206555")
    assert len(rest) == 2 and not rest[0].startswith("Call")              # one reason, then the number
    rows = [(f["status"], f["due_local_date"]) for f in followups.for_request(conn, request["id"])]
    assert sorted(rows) == [("cancelled", date(2026, 12, 14)), ("pending", date(2026, 12, 11))]   # still one pending
    assert len(drafts.outbox(conn, request["id"])) == 1                  # naming a backup contacts nobody


def test_a_promise_with_no_day_gets_one_question_and_changes_nothing(conn, family):
    sent_request(conn, family)
    request = care_requests.latest_request(conn, family["id"])
    reply = turn(conn, family, "they said they'd call back soon", Extraction(intent="office_promised"), 10)
    assert reply == care.WHAT_DAY
    assert [f["status"] for f in followups.for_request(conn, request["id"])] == ["pending"]


def test_a_promised_day_not_in_her_words_or_with_nothing_sent_is_not_acted_on(conn, family):
    reply = turn(conn, family, "ok", Extraction(intent="office_promised", office_promised_by=date(2026, 12, 18),
                                                office_promised_quote="by friday"), 0)
    assert reply == NOTHING_OPEN
    turn(conn, family, "need a scoliosis doc", Extraction(**ORTHO), 1)
    reply = turn(conn, family, BY_FRIDAY, Extraction(intent="office_promised", office_promised_by=date(2026, 12, 18),
                                                     office_promised_quote=BY_FRIDAY), 2)
    assert reply == care.NOTHING_OUT


def test_check_in_for_a_promised_day_is_that_afternoon_and_never_in_the_past():
    tz, utc = "America/Los_Angeles", timezone.utc
    thursday_10am = datetime(2026, 12, 10, 18, 0, tzinfo=utc)
    assert nudge_on(date(2026, 12, 11), thursday_10am, tz) == (datetime(2026, 12, 12, 0, 0, tzinfo=utc), date(2026, 12, 11))
    assert nudge_on(date(2026, 12, 12), thursday_10am, tz)[1] == date(2026, 12, 14)          # Saturday -> Monday
    friday_5pm = datetime(2026, 12, 12, 1, 0, tzinfo=utc)                                   # the time has gone
    assert nudge_on(date(2026, 12, 11), friday_5pm, tz) == (datetime(2026, 12, 14, 18, 0, tzinfo=utc), date(2026, 12, 14))
