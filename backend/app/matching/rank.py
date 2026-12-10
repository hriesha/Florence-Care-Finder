"""Turn a family's facts into a ranked shortlist."""
from datetime import date

import psycopg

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


def rank(need: Need, providers: list[dict], today: date, limit: int = 5) -> list[Match]:
    """Best score first. Ties go to the provider we know more about, then by name."""
    matches = [score(need, p, today) for p in providers if p["specialty"] == need.specialty]
    matches.sort(key=lambda m: (-m.score, len(m.unknowns), m.provider["name"]))
    return matches[:limit]


def shortlist(conn: psycopg.Connection, family_id, child_id, specialty: str,
              today: date, limit: int = 5) -> list[Match]:
    need = need_from_facts(current_facts(conn, family_id, child_id), specialty)
    return rank(need, providers_by_specialty(conn, specialty), today, limit)


def explain(match: Match) -> str:
    """Short text for the thread: why this one, any dealbreaker, then what Florence doesn't know."""
    known = sorted((p for p in match.breakdown if p.status == "known" and p.points >= p.max * 0.8),
                   key=lambda p: -p.max)
    lines = [f"{match.provider['name']} ({match.score:.0f}/100)"]
    if known:
        lines.append("Why: " + ". ".join(p.reason for p in known[:3]) + ".")
    bad = [p for p in match.breakdown if p.status == "known" and p.points == 0]
    if bad:
        lines.append("Watch out: " + ". ".join(p.reason for p in bad) + ".")
    if match.unknowns:
        lines.append("Not sure: " + ". ".join(u["text"] for u in match.unknowns) + ".")
    return "\n".join(lines)
