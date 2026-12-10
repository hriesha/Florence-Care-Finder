"""Score one provider against what a family needs.

Each criterion returns points, a reason in plain words, and whether the data behind it is
known, stale or unknown. Unknown never counts as yes or as no: it gets a low middle score and
is listed so Dana can see what Florence doesn't know.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.matching.geo import ZIP_CENTRES, miles_between

STALE_AFTER = timedelta(days=365)

# Max points per criterion. They add up to 100.
WEIGHTS = {
    "condition": 30,
    "insurance": 30,
    "accepting_new": 15,
    "wait": 10,
    "distance": 10,
    "parent_notes": 5,
}


@dataclass(frozen=True)
class Need:
    specialty: str
    condition: str | None = None    # the diagnosis in the family's words
    plan: str | None = None
    zip: str | None = None


@dataclass
class Part:
    criterion: str
    points: float
    max: int
    reason: str
    status: str = "known"            # known | stale | unknown
    verified_at: date | None = None

    def as_dict(self) -> dict:
        return {
            "criterion": self.criterion,
            "points": self.points,
            "max": self.max,
            "reason": self.reason,
            "status": self.status,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
        }


@dataclass
class Match:
    provider: dict
    score: float
    breakdown: list[Part]
    unknowns: list[dict] = field(default_factory=list)


def _is_stale(verified_at: date | None, today: date) -> bool:
    return verified_at is None or today - verified_at > STALE_AFTER


def _checked(verified_at: date | None) -> str:
    return f"last checked {verified_at:%b %Y}" if verified_at else "never checked"


def _condition(need: Need, p: dict) -> Part:
    top = WEIGHTS["condition"]
    subs = p["subspecialties"]
    if not need.condition:
        return Part("condition", top / 2, top, "No diagnosis on file to match against", "unknown")
    if subs is None:
        return Part("condition", 12, top, "Don't know which conditions they focus on", "unknown")
    hits = [s for s in subs if s.lower() in need.condition.lower()]
    if hits:
        return Part("condition", top, top, f"Lists {', '.join(hits)}")
    return Part("condition", 8, top, f"Doesn't list this condition. Lists {', '.join(subs)}")


def _insurance(need: Need, p: dict, today: date) -> Part:
    top = WEIGHTS["insurance"]
    plans, at = p["accepted_plans"], p["accepted_plans_verified_at"]
    if not need.plan:
        return Part("insurance", top / 2, top, "No insurance plan on file to check", "unknown")
    if plans is None:
        return Part("insurance", 12, top, f"Don't know if they take {need.plan}", "unknown")
    stale = _is_stale(at, today)
    status = "stale" if stale else "known"
    if not plans:
        return Part("insurance", 6, top, f"Office lists no plans, {_checked(at)}", "unknown", at)
    if need.plan in plans:
        if stale:
            return Part("insurance", 20, top, f"Took {need.plan}, but {_checked(at)}", status, at)
        return Part("insurance", top, top, f"Takes {need.plan}, {_checked(at)}", status, at)
    if stale:
        return Part("insurance", 5, top, f"Didn't list {need.plan}, but {_checked(at)}", status, at)
    return Part("insurance", 0, top, f"Doesn't list {need.plan}, {_checked(at)}", status, at)


def _accepting(p: dict, today: date) -> Part:
    top = WEIGHTS["accepting_new"]
    accepting, at = p["accepting_new"], p["accepting_new_verified_at"]
    if accepting is None:
        return Part("accepting_new", 6, top, "Don't know if they're taking new patients", "unknown")
    stale = _is_stale(at, today)
    status = "stale" if stale else "known"
    if accepting:
        if stale:
            return Part("accepting_new", 10, top, f"Was taking new patients, but {_checked(at)}", status, at)
        return Part("accepting_new", top, top, f"Taking new patients, {_checked(at)}", status, at)
    if stale:
        return Part("accepting_new", 3, top, f"Wasn't taking new patients, but {_checked(at)}", status, at)
    return Part("accepting_new", 0, top, f"Not taking new patients, {_checked(at)}", status, at)


def _wait(p: dict, today: date) -> Part:
    top = WEIGHTS["wait"]
    days, at = p["next_opening_days"], p["next_opening_verified_at"]
    if days is None:
        return Part("wait", 4, top, "Don't know how long the wait is", "unknown")
    points = 10 if days <= 14 else 8 if days <= 30 else 5 if days <= 60 else 3 if days <= 90 else 1
    if _is_stale(at, today):
        return Part("wait", round(points * 0.6, 1), top,
                    f"Next opening was about {days} days out, but {_checked(at)}", "stale", at)
    return Part("wait", points, top, f"Next opening in about {days} days, {_checked(at)}", "known", at)


def _distance(need: Need, p: dict) -> Part:
    top = WEIGHTS["distance"]
    home = ZIP_CENTRES.get(need.zip or "")
    if home is None or p["lat"] is None or p["lng"] is None:
        return Part("distance", 4, top, "Don't know how far it is from you", "unknown")
    miles = miles_between(home, (p["lat"], p["lng"]))
    points = 10 if miles <= 3 else 8 if miles <= 8 else 6 if miles <= 15 else 3 if miles <= 30 else 1
    return Part("distance", points, top, f"About {miles:.0f} miles from {need.zip}" if miles >= 1
                else f"Under a mile from {need.zip}")


def _parent_notes(p: dict) -> Part:
    top = WEIGHTS["parent_notes"]
    count, avg = p.get("note_count") or 0, p.get("note_sentiment")
    if not count or avg is None:
        return Part("parent_notes", 2, top, "No notes from other parents yet", "unknown")
    points = round((avg + 1) / 2 * top, 1)           # -1..1 -> 0..5
    mood = "mostly good" if avg > 0.3 else "mostly bad" if avg < -0.3 else "mixed"
    return Part("parent_notes", points, top, f"{count} parent notes, {mood}")


_UNKNOWN_FIELD = {
    "condition": "subspecialties",
    "insurance": "accepted_plans",
    "accepting_new": "accepting_new",
    "wait": "next_opening_days",
    "distance": "location",
    "parent_notes": "parent_notes",
}


def score(need: Need, provider: dict, today: date) -> Match:
    parts = [
        _condition(need, provider),
        _insurance(need, provider, today),
        _accepting(provider, today),
        _wait(provider, today),
        _distance(need, provider),
        _parent_notes(provider),
    ]
    unknowns = [
        {
            "field": _UNKNOWN_FIELD[part.criterion],
            "status": part.status,
            "verified_at": part.verified_at.isoformat() if part.verified_at else None,
            "text": part.reason,
        }
        for part in parts if part.status != "known"
    ]
    return Match(provider, round(sum(part.points for part in parts), 1), parts, unknowns)
