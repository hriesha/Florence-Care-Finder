"""Wording for what Florence sends to an office. Built only from facts on file, each one cited.
A fact that isn't on file is left out, never filled in."""


def request_draft(parent_name: str, child_name: str | None, specialty: str, facts: dict[str, dict]) -> dict:
    """facts: key -> {id, value}. Returns subject, body and the ids of every fact the body uses."""
    used = []

    def fact(key: str) -> str | None:
        row = facts.get(key)
        if row:
            used.append(row["id"])
            return row["value"]
        return None

    child = child_name or "their child"
    age, diagnosis = fact("age"), fact("diagnosis")
    plan, home_zip = fact("insurance_plan"), fact("zip")
    prior = fact("prior_orthopedist") if specialty == "pediatric orthopedics" else None
    moved_from = fact("moved_from") if prior else None

    who = f"{child} (age {age})" if age else child
    lines = [
        "Hello,",
        "",
        f"I'm Florence, an assistant writing on behalf of {parent_name}, parent of {who}. "
        f"The family is looking for a new patient appointment in {specialty}.",
        "",
    ]
    if diagnosis:
        lines.append(f"Diagnosis: {diagnosis}")
    if plan:
        lines.append(f"Insurance: {plan}")
    if home_zip:
        lines.append(f"Home zip: {home_zip}")
    if prior:
        lines.append(f"Previously seen by: {prior}" + (f" ({moved_from})" if moved_from else ""))
    lines += [
        "",
        "Could you tell us your next new patient opening, whether you take this plan, and "
        "anything you need from the family beforehand?",
        "",
        "Thank you,",
        f"Florence, for {parent_name}",
    ]
    subject = f"New patient request: {child}" + (f", age {age}" if age else "")
    return {"subject": subject, "body": "\n".join(lines), "fact_ids": used}


def with_note(body: str, parent_name: str, note: str) -> str:
    """Add Dana's own words to a draft, above the sign-off, marked as hers."""
    head, sep, tail = body.rpartition("\n\nThank you,")
    return f"{head}\n\nNote from {parent_name}: {note.strip()}{sep}{tail}"


def follow_up_draft(original: dict, sent_on: str) -> dict:
    return {
        "subject": f"Following up: {original['subject']}",
        "body": (f"Hello,\n\nFollowing up on the request below, sent {sent_on}. "
                 "Could you let us know if you're able to see this patient?\n\n"
                 f"Thank you,\nFlorence\n\n----- Original request -----\n{original['body']}"),
        "fact_ids": list(original["fact_ids"]),
    }
