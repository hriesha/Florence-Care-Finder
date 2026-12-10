"""Burst buffer. Parents text in fragments, so wait for a pause and read the fragments as one turn."""
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import psycopg

from app.store import messages as store


@dataclass(frozen=True)
class Turn:
    id: uuid.UUID
    family_id: uuid.UUID
    text: str                 # the burst, one text per line, oldest first
    messages: list[dict]      # id, body, received_at

    def source_of(self, quote: str):
        """The text a quote came from, so a fact can point at it. Falls back to the last text."""
        for m in self.messages:
            if quote.lower() in m["body"].lower():
                return m["id"]
        return self.messages[-1]["id"]


def is_quiet(burst: list[dict], now: datetime, quiet_seconds: float) -> bool:
    """True once the newest text in the burst is at least quiet_seconds old."""
    return bool(burst) and now - burst[-1]["received_at"] >= timedelta(seconds=quiet_seconds)


def take_turn(conn: psycopg.Connection, family_id, now: datetime, quiet_seconds: float) -> Turn | None:
    """Claim the family's open burst as one turn, or None if she may still be typing.

    Claiming stamps every text with the turn id in this transaction, so two workers can't
    both answer the same burst.
    """
    burst = store.open_burst(conn, family_id)
    if not is_quiet(burst, now, quiet_seconds):
        return None
    turn_id = uuid.uuid4()
    store.close_burst(conn, [m["id"] for m in burst], turn_id)
    return Turn(turn_id, family_id, "\n".join(m["body"] for m in burst), burst)
