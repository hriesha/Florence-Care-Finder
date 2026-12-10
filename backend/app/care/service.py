"""Care request steps: pick a provider, draft, approve, send, park, and hear back.

Each function does one step, moves the state with a logged reason, and returns what Florence
says to Dana. Nothing reaches the outbox without an approval on that exact draft version.
"""
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import psycopg

from app.care import drafts as wording
from app.care import research
from app.followups.schedule import nudge_due, nudge_on
from app.store import care_requests, drafts, facts, families, followups, messages, providers

NOTHING_TO_SEND = "There's nothing waiting for your yes right now."
NOTHING_TO_EDIT = "There's no unsent draft to change. Pick a provider and I'll write one."
STILL_WAITING = "The draft is still waiting. Say yes to send it, or tell me what to add."
CANT_REWRITE = ("I couldn't reword it that way without changing the details, so I've left it as it was.\n\n"
                "Tell me what to add or take out and I'll do that.")
NOTHING_OUT = "There's no request out with an office right now, so there's nothing for me to chase yet."
WHAT_DAY = "What day did they say? I'll check in with you the morning after."
ALREADY_CHASED = "Got it. I've already sent the one follow-up, so I'll tell you as soon as they answer."
CHANGE_HOW = ("What would you change? Tell me in your own words and I'll add it, "
              "or pick a different office from the list.")
WHICH_ONE = "Which one? Reply with its number on the list or its name."
CAN_ASK = "I can ask an office for an appointment."
STILL_HERE = "Your options are still here."
PARKED = "Okay, I've set this aside and won't nudge you about it. Text me when you want to pick it back up."


def draft_link(request_id) -> str:
    return f"{os.environ.get('PUBLIC_URL', 'http://localhost:5173')}/draft.html?r={request_id}"


def _day(dt: datetime, tz: str) -> str:
    local = dt.astimezone(ZoneInfo(tz))
    return f"{local:%A, %b} {local.day}"


def _prior_specialty(conn: psycopg.Connection, request: dict) -> str | None:
    known = facts.current_facts(conn, request["family_id"], request["child_id"])
    prior = research.prior_provider(conn, known)
    return prior["specialty"] if prior else None


def which_one(conn: psycopg.Connection, request: dict, lead: str) -> str:
    """She wants to go ahead but hasn't said with whom: offer the top pick or the list."""
    shortlist = care_requests.current_shortlist(conn, request["id"])
    if not shortlist:
        return WHICH_ONE
    link = f"{os.environ.get('PUBLIC_URL', 'http://localhost:5173')}/shortlist.html?r={request['id']}"
    options = [f"{row['rank']}. {row['name']}" + (" (my top pick)" if row["rank"] == 1 else "")
               for row in shortlist[:3]]
    return "\n\n".join([
        f"{lead} Which one?",
        "\n".join(options),
        f"Details on each:\n{link}",
        "Reply with a number.\nNothing goes out until you've read it and said yes.",
    ])


def pick(conn: psycopg.Connection, request: dict, option: int | None, message_id) -> str:
    """Dana chose an option. Write the request to that office and ask before sending."""
    shortlist = care_requests.current_shortlist(conn, request["id"])
    row = next((r for r in shortlist if r["rank"] == option), None)
    if row is None:
        return which_one(conn, request, CAN_ASK)
    provider = providers.get_provider(conn, row["provider_id"])
    if not provider["email"]:
        return f"I don't have an email for {provider['name']}, so I can't send them a request. Want a different one?"
    family = families.get_family(conn, request["family_id"])
    kids = {k["id"]: k["first_name"] for k in families.children(conn, request["family_id"])}
    text = wording.request_draft(
        family["parent_name"], kids.get(request["child_id"]), request["specialty"],
        facts.current_fact_rows(conn, request["family_id"], request["child_id"]),
        prior_specialty=_prior_specialty(conn, request))
    drafts.create_draft(conn, request["id"], "request", provider["email"], **text)
    care_requests.set_chosen(conn, request["id"], provider["id"])
    care_requests.set_state(conn, request["id"], "drafted", f"Dana picked {provider['name']}", message_id)
    return (f"Here's what I'd send to {provider['name']}:\n{draft_link(request['id'])}\n\n"
            "Send it? Say yes, or tell me what to add.")


def add_note(conn: psycopg.Connection, request: dict, note: str, message_id) -> str:
    """Dana wants something added. That makes a new version, which needs its own yes."""
    draft = drafts.latest_draft(conn, request["id"])
    if draft is None or draft["sent_at"] is not None:
        return NOTHING_TO_EDIT
    family = families.get_family(conn, request["family_id"])
    new = drafts.create_draft(
        conn, request["id"], draft["kind"], draft["to_address"], draft["subject"],
        wording.with_note(draft["body"], family["parent_name"], note), draft["fact_ids"], made_by="dana")
    care_requests.set_state(conn, request["id"], request["state"] if draft["kind"] == "follow_up" else "drafted",
                            f"draft v{new['version']}: Dana added a note", message_id)
    return f"Added. Here's the new version:\n{draft_link(request['id'])}\n\nSend this one?"


def rewrite(conn: psycopg.Connection, request: dict, instruction: str, message_id, write) -> str:
    """Dana said how the draft should read ("send it as though I wrote it"). The model rewords
    it; the result is only kept if every fact survived and no new number appeared. It is a
    new version, so it still needs her yes."""
    draft = drafts.latest_draft(conn, request["id"])
    if draft is None or draft["sent_at"] is not None:
        return NOTHING_TO_EDIT
    if draft["kind"] != "request":
        return CHANGE_HOW
    family = families.get_family(conn, request["family_id"])
    rows = facts.current_fact_rows(conn, request["family_id"], request["child_id"])
    values = {key: row["value"] for key, row in rows.items()}
    body = write(draft["body"], instruction, family["parent_name"], values)
    problems = wording.facts_kept(body, draft["body"], list(values.values()), allowed=instruction)
    if problems:
        care_requests.set_state(conn, request["id"], "drafted",
                                "reworded draft thrown away: " + ", ".join(problems), message_id)
        return CANT_REWRITE
    new = drafts.create_draft(conn, request["id"], "request", draft["to_address"], draft["subject"],
                              body, draft["fact_ids"], made_by="florence")
    care_requests.set_state(conn, request["id"], "drafted",
                            f"draft v{new['version']}: reworded as Dana asked", message_id)
    return (f"Done. Here's the new version:\n{draft_link(request['id'])}\n\n"
            "Send this one? If it's still not right, tell me what to change.")


def _next_best(conn: psycopg.Connection, request: dict) -> list[str]:
    """The best option on her list other than the office she's waiting on: name, why, and a
    number she can call. Florence doesn't contact them; that would need its own yes."""
    for row in care_requests.current_shortlist(conn, request["id"]):
        if row["provider_id"] == request.get("chosen_provider"):
            continue
        provider = providers.get_provider(conn, row["provider_id"])
        good = sorted((p for p in row["breakdown"]
                       if p.get("status") == "known" and p.get("max") and p["points"] >= 0.8 * p["max"]),
                      key=lambda p: -p["max"])
        lines = [provider["name"]]
        if good:
            lines.append(good[0]["reason"].split(", last checked")[0])
        if provider.get("phone"):
            lines.append(f"Call: {provider['phone']}")
        return lines
    return []


def office_promised(conn: psycopg.Connection, request: dict, promised: date | None, message_id,
                    now: datetime) -> str:
    """Dana says when the office told her they'd get back. The check-in moves to the morning
    after that day, replacing the default three-day one. Still one check-in, still once."""
    if request["state"] not in ("sent", "awaiting_reply"):
        return NOTHING_OUT
    if promised is None:
        return WHAT_DAY
    if any(f["kind"] == "chase_office" for f in followups.for_request(conn, request["id"])):
        return ALREADY_CHASED
    family = families.get_family(conn, request["family_id"])
    due_at, local_date = nudge_on(promised, now, family["tz"])
    followups.cancel_open(conn, request["id"])
    followups.schedule(conn, request["id"], "nudge_parent", due_at, local_date, family["tz"])
    care_requests.set_state(conn, request["id"], request["state"],
                            f"office promised an answer by {promised}; check-in moved to {local_date}", message_id)
    said = f"{promised:%A, %b} {promised.day}"
    local = due_at.astimezone(ZoneInfo(family["tz"]))
    when = f"{local:%A} {'afternoon' if local.hour >= 12 else 'morning'}"
    blocks = [f"Got it, they said by {said}.", f"I'll check in with you {when} to see if they called."]
    backup = _next_best(conn, request)
    if backup:
        blocks.append("While you wait, your next best option:")
        blocks.append("\n".join(backup))
    return "\n\n".join(blocks)


def revise(conn: psycopg.Connection, request: dict, message_id) -> str:
    """Dana said "change it" without saying how. Florence gets one go: the same facts, said
    shorter. If she's had that go already, ask what to change instead of guessing again."""
    draft = drafts.latest_draft(conn, request["id"])
    if draft is None or draft["sent_at"] is not None:
        return NOTHING_TO_EDIT
    if draft["kind"] != "request" or drafts.florence_already_revised(conn, request["id"], draft["kind"]):
        return CHANGE_HOW
    family = families.get_family(conn, request["family_id"])
    kids = {k["id"]: k["first_name"] for k in families.children(conn, request["family_id"])}
    text = wording.request_draft(
        family["parent_name"], kids.get(request["child_id"]), request["specialty"],
        facts.current_fact_rows(conn, request["family_id"], request["child_id"]), short=True,
        prior_specialty=_prior_specialty(conn, request))
    for note in wording.notes_in(draft["body"], family["parent_name"]):
        text["body"] = wording.with_note(text["body"], family["parent_name"], note)
    new = drafts.create_draft(conn, request["id"], "request", draft["to_address"], **text, made_by="florence")
    care_requests.set_state(conn, request["id"], "drafted",
                            f"draft v{new['version']}: Florence's shorter version", message_id)
    return (f"Here's a shorter version that gets to the point faster:\n{draft_link(request['id'])}\n\n"
            "Send this one? If it's still not right, tell me what to change.")


def approve(conn: psycopg.Connection, request: dict, message_id, now: datetime) -> str:
    """Dana said yes. Approve the newest draft, send exactly that, and set one check-in."""
    draft = drafts.latest_draft(conn, request["id"])
    if draft is None or draft["sent_at"] is not None:
        return NOTHING_TO_SEND
    family = families.get_family(conn, request["family_id"])
    provider = providers.get_provider(conn, request["chosen_provider"])
    drafts.approve(conn, draft["id"], message_id)
    care_requests.set_state(conn, request["id"], "approved", f"Dana approved draft v{draft['version']}", message_id)
    if not drafts.send(conn, draft["id"]):
        return NOTHING_TO_SEND
    care_requests.set_state(conn, request["id"], "sent", f"draft v{draft['version']} sent to {draft['to_address']}")

    if draft["kind"] == "follow_up":
        local_date = now.astimezone(ZoneInfo(family["tz"])).date()
        followups.record_fired(conn, request["id"], "chase_office", now, local_date, family["tz"])
        care_requests.set_state(conn, request["id"], "awaiting_reply", "followed up with the office once")
        return (f"Sent the follow-up to {provider['name']}. That's the one follow-up I'll send; "
                "I'll tell you as soon as they answer.")

    due_at, local_date = nudge_due(now, family["tz"])
    followups.schedule(conn, request["id"], "nudge_parent", due_at, local_date, family["tz"])
    care_requests.set_state(conn, request["id"], "awaiting_reply", f"check in with Dana on {local_date}")
    return (f"Sent to {provider['name']}.\n\nIf they haven't answered by {_day(due_at, family['tz'])}, "
            "I'll check in with you once.")


def park(conn: psycopg.Connection, request: dict, message_id) -> str:
    followups.cancel_open(conn, request["id"])
    care_requests.set_state(conn, request["id"], "parked", "Dana said not now", message_id)
    return PARKED


def office_replied(conn: psycopg.Connection, request_id, body: str, outcome: str | None) -> str | None:
    """An office answered (simulated). Tell Dana, stop any check-in, and move the request.

    outcome: 'booked', 'declined', or None when the reply needs Dana to read it.
    Returns what Florence told Dana, or None if the request isn't waiting on a reply.
    """
    request = care_requests.get_request(conn, request_id)
    if request is None or request["state"] != "awaiting_reply":
        return None
    provider = providers.get_provider(conn, request["chosen_provider"])
    followups.cancel_open(conn, request_id)
    text = f"{provider['name']} replied: \"{body.strip()}\""
    if outcome == "booked":
        care_requests.set_state(conn, request_id, "booked", "office confirmed an appointment")
        text += "\nI've marked this as booked."
    elif outcome == "declined":
        care_requests.set_state(conn, request_id, "shortlisted", "office said no")
        text += "\nWant me to try the next one on the list?"
    else:
        care_requests.set_state(conn, request_id, "awaiting_reply", "office replied")
    messages.add_message(conn, request["family_id"], "out", text)
    return text
