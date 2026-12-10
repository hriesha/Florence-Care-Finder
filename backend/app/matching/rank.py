"""Turn a family's facts and preferences into a ranked shortlist."""
from datetime import date

import psycopg

from app.matching.preferences import ASK, Preferences, must_texts, ranked_for
from app.matching.score import Match, Need, score, too_far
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


def shared_focus(prior: dict | None, provider: dict) -> list[str]:
    """Focus areas a provider has in common with the child's previous doctor."""
    if not prior or prior.get("specialty") != provider.get("specialty"):
        return []
    mine = {s.lower() for s in provider.get("subspecialties") or []}
    return [s for s in prior.get("subspecialties") or [] if s.lower() in mine]


def rank(need: Need, providers: list[dict], today: date, limit: int = 5,
         prefs: Preferences = Preferences(), prior: dict | None = None) -> list[Match]:
    """Providers that fail a must, or sit outside the family's area, are left out. Ones that
    meet every must come first, then ones we can't confirm. Within each: best score, then the
    one we know more about, then name. prior is the child's previous doctor, if we found them:
    it doesn't change the order, it adds what each option has in common with them."""
    matches = [m for p in providers
               if p["specialty"] == need.specialty and not too_far(need, p)
               and (not prior or p.get("id") != prior.get("id"))
               if (m := score(need, p, today, prefs)) is not None]
    for m in matches:
        m.like_prior = shared_focus(prior, m.provider)
    matches.sort(key=lambda m: (bool(m.unconfirmed), -m.score, len(m.unknowns), m.provider["name"]))
    return matches[:limit]


def shortlist(conn: psycopg.Connection, family_id, child_id, specialty: str, today: date,
              limit: int = 5, prefs: Preferences = Preferences()) -> list[Match]:
    need = need_from_facts(current_facts(conn, family_id, child_id), specialty)
    return rank(need, providers_by_specialty(conn, specialty), today, limit, prefs)


def explain(match: Match) -> str:
    """The longer version for the shortlist page: why, any dealbreaker, what Florence doesn't know."""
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


def headline(match: Match) -> str:
    """One pick in a breath: two best reasons and the one caveat that matters most."""
    counted = [p for p in match.breakdown if p.max > 0 and p.status == "known"]
    good = sorted((p for p in counted if p.fit >= 0.8), key=lambda p: -p.max)[:2]
    reasons = [p.reason.split(", last checked")[0] for p in good]
    caveats = (match.unconfirmed
               or [p.reason.split(", last checked")[0] for p in counted if p.fit == 0]
               or [u["text"] for u in match.unknowns])
    text = match.provider["name"]
    if reasons:
        text += ". " + reasons[0] + "".join(f", {r[0].lower()}{r[1:]}" for r in reasons[1:])
    text += "."
    if caveats:
        text += f" {caveats[0]}."
    return text


SHOWN = 3          # options spelled out in a text; the rest are one tap away
PICK = "Reply with a number to pick one."


def option_lines(number: int, match: Match, prior: dict | None = None) -> str:
    """One option as a numbered block: name, the best reason, then the caveat (or a second reason)."""
    counted = [p for p in match.breakdown if p.max > 0 and p.status == "known"]
    good = sorted((p for p in counted if p.fit >= 0.8), key=lambda p: -p.max)[:2]
    reasons = [p.reason.split(", last checked")[0] for p in good]
    caveats = (match.unconfirmed
               or [p.reason.split(", last checked")[0] for p in counted if p.fit == 0]
               or [u["text"] for u in match.unknowns])
    details = reasons[:1] + (caveats[:1] or reasons[1:2])
    return "\n".join([f"{number}. {match.provider['name']}"] + [f"   {d}" for d in details])


def thread_text(matches: list[Match], prefs: Preferences = Preferences(), link: str | None = None,
                prior: dict | None = None) -> str:
    """What Florence texts back: a short numbered list she can answer with one digit.

    Blocks are separated by a blank line so the text can be skimmed. Scores, breakdowns and
    anything past the first three stay on the shortlist page.
    """
    asked = ranked_for(prefs)
    if not matches:
        return summarize(matches, prefs)
    blocks = []
    if must_texts(prefs) and matches[0].unconfirmed:
        blocks.append(summarize(matches, prefs))
    shown = matches[:SHOWN]
    lead = "Closest I have" if matches[0].unconfirmed else ("Top pick" if len(shown) == 1 else f"Top picks")
    blocks.append(f"{lead}:")
    blocks += [option_lines(n, m, prior) for n, m in enumerate(shown, 1)]
    alike = [str(n) for n, m in enumerate(shown, 1) if m.like_prior]
    if prior and alike:
        blocks.append(f"Same focus as {prior['name']}: {', '.join(alike)}.")
    if link:
        blocks.append(f"All {len(matches)}, with details:\n{link}")
    blocks.append(PICK + "\n" + (asked if asked else ASK))
    return "\n\n".join(blocks)
