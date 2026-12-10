"""Follow-up worker. Claims due rows, then checks in with Dana once per row.

Claim and send are separate transactions. The check-in text, its draft and the 'fired' mark
are written together, so a crash leaves either all of it or a claimed row that gets picked
up again after RECLAIM_AFTER. A restart can delay a check-in; it can't send it twice.
"""
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.care import drafts as wording
from app.care.service import draft_link
from app.followups.schedule import in_quiet_hours, quiet_ends
from app.store import care_requests, drafts, families, followups, messages, providers
from app.store.db import connect

log = logging.getLogger(__name__)
RECLAIM_AFTER = timedelta(minutes=5)


def _check_in(conn, row: dict, now: datetime) -> str:
    """Handle one claimed row. Returns what happened, for the log and tests."""
    request = care_requests.get_request(conn, row["care_request_id"])
    if request["state"] != "awaiting_reply":
        followups.cancel(conn, row["id"])                 # answered, parked or booked since
        return "cancelled"
    family = families.get_family(conn, request["family_id"])
    local = now.astimezone(ZoneInfo(family["tz"]))
    if in_quiet_hours(local.time(), family["quiet_start"], family["quiet_end"]):
        followups.postpone(conn, row["id"], quiet_ends(now, family["tz"], family["quiet_end"]))
        return "postponed"

    provider = providers.get_provider(conn, request["chosen_provider"])
    original = drafts.first_sent(conn, request["id"])
    sent_local = original["sent_at"].astimezone(ZoneInfo(family["tz"]))
    sent_on = f"{sent_local:%A, %b} {sent_local.day}"
    text = wording.follow_up_draft(original, sent_on)
    drafts.create_draft(conn, request["id"], "follow_up", original["to_address"], **text)
    messages.add_message(
        conn, request["family_id"], "out",
        f"{provider['name']} hasn't answered the request I sent {sent_on}. "
        f"Want me to send one follow-up? Here's what it says: {draft_link(request['id'])}\n"
        "Yes to send it, or not now.")
    care_requests.set_state(conn, request["id"], "awaiting_reply", "checked in with Dana: office is quiet")
    followups.mark_fired(conn, row["id"], now)
    return "fired"


def tick(now: datetime | None = None, only_request=None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    with connect() as conn:                               # commit the claims first
        claimed = followups.claim_due(conn, now, RECLAIM_AFTER, only_request)
    results = []
    for row in claimed:
        try:
            with connect() as conn:
                results.append(_check_in(conn, row, now))
        except Exception:
            log.exception("follow-up %s failed; it will be reclaimed", row["id"])
            results.append("failed")
    return results
