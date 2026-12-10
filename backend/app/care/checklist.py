"""Starter checklist: what Dana told Florence, what Florence found, and what to do next.

Built only when she asks for it, from facts on file and directory lookups. Every line says
where it came from. To-do progress is read live from her care requests.
"""
import os

import psycopg

from app.care import research
from app.store import care_requests, checklists, facts, families

LABELS = {
    "age": "Age", "diagnosis": "Diagnosis", "insurance_plan": "Insurance", "zip": "Home zip",
    "moved_from": "Moved from", "prior_provider": "Previous doctor", "known_local_providers": "Local doctors you know",
}
DONE_STATES = {"booked", "closed"}
STARTED_STATES = {"searching", "shortlisted", "drafted", "approved", "sent", "awaiting_reply"}


def checklist_link(family_id) -> str:
    return f"{os.environ.get('PUBLIC_URL', 'http://localhost:5173')}/checklist.html?f={family_id}"


def _article(specialty: str) -> str:
    return "an" if specialty[0] in "aeiou" else "a"


def build(conn: psycopg.Connection, family_id, child_id) -> dict:
    family = families.get_family(conn, family_id)
    kids = {k["id"]: k["first_name"] for k in families.children(conn, family_id)}
    child = kids.get(child_id) or "your child"
    known = facts.current_facts(conn, family_id, child_id)
    prior = research.prior_provider(conn, known)
    plan, home_zip = known.get("insurance_plan"), known.get("zip")

    told = [{"label": LABELS.get(f["key"], f["key"]), "value": f["value"], "quote": f["quote"]}
            for f in facts.fact_sources(conn, family_id, child_id)]

    found, todo = [], []
    specialties = []
    if prior:
        focus = prior.get("subspecialties") or []
        found.append({
            "text": f"{prior['name']} is listed under {prior['specialty']}"
                    + (f", focus: {', '.join(focus)}." if focus else "."),
            "source": "provider directory",
        })
        specialties.append(prior["specialty"])
    for specialty in research.likely_specialties(known.get("diagnosis")):
        if specialty not in specialties:
            specialties.append(specialty)

    for specialty in specialties:
        local = research.nearby(conn, specialty, home_zip)
        takes = [p for p in local if plan and p["accepted_plans"] and plan in p["accepted_plans"]]
        unknown = [p for p in local if p["accepted_plans"] is None]
        if plan:
            found.append({
                "text": f"{len(local)} {specialty} providers near {home_zip or 'you'}: {len(takes)} list {plan}, "
                        f"{len(unknown)} don't say which plans they take.",
                "source": "provider directory",
            })
        from_prior = bool(prior and prior["specialty"] == specialty)
        todo.append({
            "specialty": specialty,
            "title": f"Find {_article(specialty)} {specialty} provider" + (f" to take over from {prior['name']}" if from_prior else ""),
            "why": (f"{child} saw {prior['name']} for this before the move." if from_prior
                    else f"Often needed with {child}'s diagnosis. Skip it if {child} doesn't need one."),
            "basis": "from what you told me" if from_prior else "common with this diagnosis, not something you told me",
            "say": f"find {_article(specialty)} {specialty} provider for {child}",
        })

    if prior:
        contact = " or ".join(c for c in (prior.get("phone"), prior.get("email")) if c)
        todo.append({
            "specialty": None,
            "title": f"Ask {prior['name']} to send {child}'s records",
            "why": "A new office will want the history. I can't request records for you yet."
                   + (f" Their contact: {contact}." if contact else ""),
            "basis": "from what you told me",
            "say": None,
        })

    missing = []
    for key in ("diagnosis", "insurance_plan", "zip"):
        if key not in known:
            missing.append(f"{LABELS[key]}: you haven't told me yet.")
    if known.get("prior_provider") and not prior:
        missing.append(f"I couldn't find {known['prior_provider']} in my directory.")
    missing.append(f"Any other doctors or therapists {child} saw before. Tell me and I'll look for a match here.")

    return {
        "title": f"Getting {child}'s care set up" + (" after the move" if known.get("moved_from") else ""),
        "parent": family["parent_name"], "child": child,
        "told": told, "found": found, "todo": todo, "missing": missing,
    }


def create(conn: psycopg.Connection, family_id, child_id, message_id) -> str:
    """Build and store the checklist, and return Florence's text with the link."""
    content = build(conn, family_id, child_id)
    checklists.save(conn, family_id, content, message_id)
    count = len(content["todo"])
    return (f"Here's a starter checklist for {content['child']}, {count} things to line up:\n"
            f"{checklist_link(family_id)}\n\n"
            "Each one says where it came from. Tap one to have me start on it.")


def with_progress(conn: psycopg.Connection, family_id, content: dict) -> dict:
    """Add live status to each to-do from the family's care requests."""
    states = care_requests.states_by_specialty(conn, family_id)
    todo = []
    for item in content["todo"]:
        request = states.get(item["specialty"]) if item["specialty"] else None
        state = request["state"] if request else None
        status = "done" if state in DONE_STATES else "started" if state in STARTED_STATES else "todo"
        todo.append({**item, "status": status, "state": state, "request_id": request["id"] if request else None})
    return {**content, "todo": todo}
