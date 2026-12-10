"""Wording for what Florence sends to an office. Built only from facts on file, each one cited.
A fact that isn't on file is left out, never filled in."""
import re



def request_draft(parent_name: str, child_name: str | None, specialty: str, facts: dict[str, dict],
                  short: bool = False, prior_specialty: str | None = None) -> dict:
    """facts: key -> {id, value}. Returns subject, body and the ids of every fact the body uses.

    short=True is Florence's second attempt: the same facts, fewer words, the ask up front.
    """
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
    # Name the old doctor only when they were this kind of specialist.
    prior = fact("prior_provider") if prior_specialty == specialty else None
    moved_from = fact("moved_from") if prior else None

    who = f"{child} (age {age})" if age else child
    if short:
        opening = f"Do you have a new patient opening in {specialty} for {who}?"
        closing = "Please reply with your next opening and anything you need from the family."
        sign_off = f"Florence, an assistant writing for {parent_name}"
    else:
        opening = (f"I'm Florence, an assistant writing on behalf of {parent_name}, parent of {who}. "
                   f"The family is looking for a new patient appointment in {specialty}.")
        closing = ("Could you tell us your next new patient opening, whether you take this plan, and "
                   "anything you need from the family beforehand?")
        sign_off = f"Florence, for {parent_name}"
    lines = ["Hello,", "", opening, ""]
    if diagnosis:
        lines.append(f"Diagnosis: {diagnosis}")
    if plan:
        lines.append(f"Insurance: {plan}")
    if home_zip:
        lines.append(f"Home zip: {home_zip}")
    if prior:
        lines.append(f"Previously seen by: {prior}" + (f" ({moved_from})" if moved_from else ""))
    lines += ["", closing, "", "Thank you,", sign_off]
    subject = f"New patient request: {child}" + (f", age {age}" if age else "")
    return {"subject": subject, "body": "\n".join(lines), "fact_ids": used}


def with_note(body: str, parent_name: str, note: str) -> str:
    """Add Dana's own words to a draft, above the sign-off, marked as hers."""
    head, sep, tail = body.rpartition("\n\nThank you,")
    return f"{head}\n\nNote from {parent_name}: {note.strip()}{sep}{tail}"


def notes_in(body: str, parent_name: str) -> list[str]:
    """Dana's own notes already in a draft, so a reworded version keeps them."""
    lead = f"Note from {parent_name}: "
    return [line[len(lead):] for line in body.split("\n") if line.startswith(lead)]


def facts_kept(new_body: str, old_body: str, fact_values: list[str], allowed: str = "") -> list[str]:
    """Check a reworded draft against the one it came from. Returns what's wrong, empty if nothing:
    a fact that went missing, or a number that wasn't in the old draft or in her instruction."""
    problems = []
    low = new_body.lower()
    for value in fact_values:
        if value.lower() in old_body.lower() and value.lower() not in low:
            problems.append(f"dropped {value!r}")
    known_numbers = set(re.findall(r"\d+", old_body + " " + allowed))
    for number in re.findall(r"\d+", new_body):
        if number not in known_numbers:
            problems.append(f"new number {number}")
    return problems


def follow_up_draft(original: dict, sent_on: str) -> dict:
    # Signed the way the request was, so a request Dana sent as herself isn't chased by "Florence".
    signed = [line for line in original["body"].split("\n") if line.strip()][-1]
    return {
        "subject": f"Following up: {original['subject']}",
        "body": (f"Hello,\n\nFollowing up on the request below, sent {sent_on}. "
                 "Could you let us know if you're able to see this patient?\n\n"
                 f"Thank you,\n{signed}\n\n----- Original request -----\n{original['body']}"),
        "fact_ids": list(original["fact_ids"]),
    }
