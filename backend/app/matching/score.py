"""Score one provider against what a family needs.

Each criterion gives a fit from 0 to 1, a reason in plain words, and whether the data behind it
is known, stale or unknown. Points are fit times that criterion's weight. Unknown never counts
as yes or as no: it gets a low middle fit and is listed so Dana can see what Florence doesn't know.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.matching.geo import ZIP_CENTRES, miles_between
from app.matching.preferences import DEFAULT_WEIGHTS, Preferences, weights_for

STALE_AFTER = timedelta(days=365)
UNKNOWN_FIT = 0.4
MAX_MILES = 60                   # beyond this a provider isn't a local option at all
WEIGHTS = DEFAULT_WEIGHTS


@dataclass(frozen=True)
class Need:
    specialty: str
    condition: str | None = None    # the diagnosis in the family's words
    plan: str | None = None
    zip: str | None = None


@dataclass
class Part:
    criterion: str
    fit: float                       # 0..1
    reason: str
    status: str = "known"            # known | stale | unknown
    verified_at: date | None = None
    max: float = 0                   # this criterion's weight, set when scored
    points: float = 0                # fit * max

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
    unconfirmed: list[str] = field(default_factory=list)   # musts we can't confirm either way
    like_prior: list[str] = field(default_factory=list)    # focus areas shared with the old doctor

    def as_dict(self) -> dict:
        """Everything the shortlist page needs to show this pick and its expandable breakdown."""
        return {
            "provider_id": str(self.provider["id"]) if self.provider.get("id") else None,
            "name": self.provider["name"],
            "score": self.score,
            "breakdown": [part.as_dict() for part in self.breakdown],
            "unknowns": self.unknowns,
            "unconfirmed": self.unconfirmed,
            "like_prior": self.like_prior,
        }


def _is_stale(verified_at: date | None, today: date) -> bool:
    return verified_at is None or today - verified_at > STALE_AFTER


def _checked(verified_at: date | None) -> str:
    return f"last checked {verified_at:%b %Y}" if verified_at else "never checked"


def _condition(need: Need, p: dict) -> Part:
    subs = p["subspecialties"]
    if not need.condition:
        return Part("condition", 0.5, "No diagnosis on file to match against", "unknown")
    if subs is None:
        return Part("condition", UNKNOWN_FIT, "Don't know which conditions they focus on", "unknown")
    hits = [s for s in subs if s.lower() in need.condition.lower()]
    if hits:
        return Part("condition", 1, f"Lists {', '.join(hits)}")
    return Part("condition", 8 / 30, f"Doesn't list this condition. Lists {', '.join(subs)}")


def _insurance(need: Need, p: dict, today: date) -> Part:
    plans, at = p["accepted_plans"], p["accepted_plans_verified_at"]
    if not need.plan:
        return Part("insurance", 0.5, "No insurance plan on file to check", "unknown")
    if plans is None:
        return Part("insurance", UNKNOWN_FIT, f"Don't know if they take {need.plan}", "unknown")
    stale = _is_stale(at, today)
    status = "stale" if stale else "known"
    if not plans:
        return Part("insurance", 0.2, f"Office lists no plans, {_checked(at)}", "unknown", at)
    if need.plan in plans:
        if stale:
            return Part("insurance", 2 / 3, f"Took {need.plan}, but {_checked(at)}", status, at)
        return Part("insurance", 1, f"Takes {need.plan}, {_checked(at)}", status, at)
    if stale:
        return Part("insurance", 1 / 6, f"Didn't list {need.plan}, but {_checked(at)}", status, at)
    return Part("insurance", 0, f"Doesn't list {need.plan}, {_checked(at)}", status, at)


def _accepting(p: dict, today: date) -> Part:
    accepting, at = p["accepting_new"], p["accepting_new_verified_at"]
    if accepting is None:
        return Part("accepting_new", UNKNOWN_FIT, "Don't know if they're taking new patients", "unknown")
    stale = _is_stale(at, today)
    status = "stale" if stale else "known"
    if accepting:
        if stale:
            return Part("accepting_new", 2 / 3, f"Was taking new patients, but {_checked(at)}", status, at)
        return Part("accepting_new", 1, f"Taking new patients, {_checked(at)}", status, at)
    if stale:
        return Part("accepting_new", 0.2, f"Wasn't taking new patients, but {_checked(at)}", status, at)
    return Part("accepting_new", 0, f"Not taking new patients, {_checked(at)}", status, at)


def _days(n: int) -> str:
    return "1 day" if n == 1 else f"{n} days"


def _wait(p: dict, today: date) -> Part:
    days, at = p["next_opening_days"], p["next_opening_verified_at"]
    if days is None:
        return Part("wait", UNKNOWN_FIT, "Don't know how long the wait is", "unknown")
    fit = 1 if days <= 14 else 0.8 if days <= 30 else 0.5 if days <= 60 else 0.3 if days <= 90 else 0.1
    if _is_stale(at, today):
        return Part("wait", fit * 0.6,
                    f"Next opening was about {_days(days)} out, but {_checked(at)}", "stale", at)
    return Part("wait", fit, f"Next opening in about {_days(days)}, {_checked(at)}", "known", at)


def _distance(need: Need, p: dict) -> Part:
    home = ZIP_CENTRES.get(need.zip or "")
    if home is None or p["lat"] is None or p["lng"] is None:
        return Part("distance", UNKNOWN_FIT, "Don't know how far it is from you", "unknown")
    miles = miles_between(home, (p["lat"], p["lng"]))
    fit = 1 if miles <= 3 else 0.8 if miles <= 8 else 0.6 if miles <= 15 else 0.3 if miles <= 30 else 0.1
    return Part("distance", fit, f"About {miles:.0f} miles from {need.zip}" if miles >= 1
                else f"Under a mile from {need.zip}")


def too_far(need: Need, p: dict) -> bool:
    """Known to be outside the family's area. Unknown location is not too far; it's unknown."""
    home = ZIP_CENTRES.get(need.zip or "")
    if home is None or p["lat"] is None or p["lng"] is None:
        return False
    return miles_between(home, (p["lat"], p["lng"])) > MAX_MILES


def _parent_notes(p: dict) -> Part:
    count, avg = p.get("note_count") or 0, p.get("note_sentiment")
    if not count or avg is None:
        return Part("parent_notes", UNKNOWN_FIT, "No notes from other parents yet", "unknown")
    mood = "mostly good" if avg > 0.3 else "mostly bad" if avg < -0.3 else "mixed"
    return Part("parent_notes", (avg + 1) / 2, f"{count} parent notes, {mood}")   # -1..1 -> 0..1


_UNKNOWN_FIELD = {
    "condition": "subspecialties",
    "insurance": "accepted_plans",
    "accepting_new": "accepting_new",
    "wait": "next_opening_days",
    "distance": "location",
    "parent_notes": "parent_notes",
}


def check_musts(parts: list[Part], provider: dict, prefs: Preferences) -> tuple[bool, list[str]]:
    """Returns (ruled out, musts we can't confirm).

    A must is met only by fresh data. Fresh data that says no rules the provider out.
    Unknown or stale data does neither: the provider stays, flagged as unconfirmed.
    """
    by_name = {part.criterion: part for part in parts}
    unconfirmed = []
    for name in prefs.must:
        part = by_name[name]
        if part.status != "known":
            unconfirmed.append(part.reason)
        elif part.fit < 1:
            return True, []
    if prefs.max_wait_days is not None:
        part = by_name["wait"]
        if part.status != "known":
            unconfirmed.append(part.reason)
        elif provider["next_opening_days"] > prefs.max_wait_days:
            return True, []
    return False, unconfirmed


def score(need: Need, provider: dict, today: date, prefs: Preferences = Preferences()) -> Match | None:
    """None means a must-have ruled this provider out."""
    weights = weights_for(prefs)
    parts = [
        _condition(need, provider),
        _insurance(need, provider, today),
        _accepting(provider, today),
        _wait(provider, today),
        _distance(need, provider),
        _parent_notes(provider),
    ]
    for part in parts:
        part.max = weights[part.criterion]
        part.points = round(part.fit * part.max, 1)

    ruled_out, unconfirmed = check_musts(parts, provider, prefs)
    if ruled_out:
        return None

    # Something Dana said doesn't matter isn't worth flagging as unknown.
    unknowns = [
        {
            "field": _UNKNOWN_FIELD[part.criterion],
            "status": part.status,
            "verified_at": part.verified_at.isoformat() if part.verified_at else None,
            "text": part.reason,
        }
        for part in parts if part.status != "known" and part.max > 0
    ]
    return Match(provider, round(sum(part.points for part in parts), 1), parts, unknowns, unconfirmed)
