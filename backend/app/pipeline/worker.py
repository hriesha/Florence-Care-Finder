"""Turn worker: finds bursts that have gone quiet and answers each as one turn."""
import logging
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.pipeline.burst import take_turn
from app.pipeline.extract import Extractor
from app.pipeline.router import handle_turn
from app.store import families, messages
from app.store.db import connect

log = logging.getLogger(__name__)
SORRY = "Sorry, something went wrong on my end. Can you send that again in a minute?"


def quiet_seconds() -> float:
    return float(os.environ.get("BURST_QUIET_SECONDS", "4"))


def tick(extract: Extractor, now: datetime | None = None, quiet: float | None = None,
         only_family=None) -> int:
    """Answer every burst that's ready (or just one family's). Returns how many turns were handled."""
    now = now or datetime.now(timezone.utc)
    quiet = quiet_seconds() if quiet is None else quiet
    with connect() as conn:
        waiting = messages.families_with_open_bursts(conn)
    if only_family is not None:
        waiting = [f for f in waiting if f == only_family]
    handled = 0
    for family_id in waiting:
        with connect() as conn:                       # one transaction per turn
            turn = take_turn(conn, family_id, now, quiet)
            if turn is None:
                continue
            family = families.get_family(conn, family_id)
            today = now.astimezone(ZoneInfo(family["tz"])).date()
            try:
                with conn.transaction():              # savepoint: a failure keeps the claim, drops the rest
                    handle_turn(conn, turn, extract, today, now)
            except Exception:
                log.exception("turn %s failed", turn.id)
                messages.add_message(conn, family_id, "out", SORRY, turn_id=turn.id)
            handled += 1
    return handled
