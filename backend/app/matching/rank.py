"""Turn a family's facts and preferences into a ranked shortlist."""
from datetime import date

import psycopg

from app.matching.preferences import Preferences, must_texts
from app.matching.score import Match, Need, score
from app.store.facts import current_facts
from app.store.providers import providers_by_specialty


def need_from_facts(facts: dict[str, str], specialty: str) -> Need:
    """Only what's on file. A missing fact stays missing and shows up as an unknown."""
    return Need(
        specialty=specialty,
        condition=facts.get("diagnosis"),
        plan=facts.get("insurance_plan"),
        zip=facts.get("zip"),
    )


def rank(need: Need, providers: list[dict], today: date, limit: int = 5,
         prefs: Preferences = Preferences()) -> list[Match]:
    """Providers that fail a must are left out. Ones that meet every must come first, then ones
    we can't confirm. Within each: best score, then the one we know more about, then name."""
    matches = [m for p in providers if p["specialty"] == need.specialty
               if (m := score(need, p, today, prefs)) is not None]
    matches.sort(key=lambda m: (bool(m.unconfirmed), -m.score, len(m.unknowns), m.provider["name"]))
    return matches[:limit]


def shortlist(conn: psycopg.Connection, family_id, child_id, specialty: str, today: date,
              limit: int = 5, prefs: Preferences = Preferences()) -> list[Match]:
    need = need_from_facts(current_facts(conn, family_id, child_id), specialty)
    return rank(need, providers_by_specialty(conn, specialty), today, limit, prefs)


def explain(match: Match) -> str:
    """Short text for the thread: why this one, any dealbreaker, then what Florence doesn't know."""
    counted = [p for p in match.breakdown if p.max > 0 and p.status == "known"]
    good = sorted((p for p in counted if p.fit >= 0.8), key=lambda p: -p.max)
    bad = [p for p in counted if p.fit == 0]
    not_sure = [u["text"] for u in match.unknowns if u["text"] not in match.unconfirmed]

    lines = [f"{match.provider['name']} ({match.score:.0f}/100)"]
    if match.unconfirmed:
        lines.append("Can't confirm a must: " + ". ".join(match.unconfirmed) + ".")
    if good:
        lines.append("Why: " + ". ".join(p.reason for p in good[:3]) + ".")
    if bad:
        lines.append("Watch out: " + ". ".join(p.reason for p in bad) + ".")
    if not_sure:
        lines.append("Not sure: " + ". ".join(not_sure) + ".")
    return "\n".join(lines)


def summarize(matches: list[Match], prefs: Preferences = Preferences()) -> str:
    """One line on how the musts played out, so an empty or shaky list is never silent."""
    musts = must_texts(prefs)
    if not musts:
        return f"{len(matches)} matches." if matches else "No providers in this specialty."
    asked = "; ".join(musts)
    confirmed = [m for m in matches if not m.unconfirmed]
    maybe = len(matches) - len(confirmed)
    if confirmed:
        tail = f" {maybe} more might, but I can't confirm it." if maybe else ""
        return f"{len(confirmed)} meet your musts ({asked}).{tail}"
    if maybe:
        return (f"No one I can confirm meets your musts ({asked}). "
                f"{maybe} might, but my info on them is missing or old. Want me to ask them?")
    return f"No one meets your musts ({asked}). Want to loosen one?"
