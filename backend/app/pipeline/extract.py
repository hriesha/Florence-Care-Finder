"""Extraction: turn one messy turn of texts into something code can act on.

Claude reads the turn and fills in a fixed shape. Every value has to come with the exact
words it was read from. Anything whose quote isn't really in the texts is thrown away
before it reaches the database: quoted or missing, never guessed.
"""
import json
from datetime import date
import re
from typing import Callable, Literal

import anthropic
from pydantic import BaseModel, Field

MODEL = "claude-opus-5-5"

Intent = Literal["find_care", "change_ranking", "explain_ranking", "pick", "approve", "edit_draft", "make_checklist", "office_promised", "not_now", "smalltalk", "other"]
Specialty = Literal["pediatric orthopedics", "pediatric neurology", "pediatric physical therapy", "orthotics"]
FactKey = Literal["age", "diagnosis", "insurance_plan", "zip", "moved_from", "prior_provider"]
Criterion = Literal["condition", "insurance", "accepting_new", "wait", "distance", "parent_notes"]
MustCriterion = Literal["condition", "insurance", "accepting_new"]

CHILD_FACTS = {"age", "diagnosis"}       # about the child; the rest are about the family


class QuotedFact(BaseModel):
    key: FactKey
    value: str
    quote: str = Field(description="The exact words from the texts this value was read from.")


class PreferenceChange(BaseModel):
    """One thing she said about ranking. Code applies these to the preferences already on the search."""
    criterion: Criterion
    weight: Literal["must", "more", "less", "ignore", "normal"]
    max_wait_days: int | None = Field(
        description="Only for a must on wait: the longest wait she'll accept, in whole days. Otherwise null.")
    quote: str = Field(description="The exact words from one text where she said this.")


class Extraction(BaseModel):
    intent: Intent
    specialty: Specialty | None = None
    specialty_quote: str | None = Field(
        None, description="The exact words that say what kind of specialist she wants.")
    facts: list[QuotedFact] = []
    preference_changes: list[PreferenceChange] = []
    pick_option: int | None = Field(
        None, description="The number, from the options in the context, of the provider she chose.")
    pick_quote: str | None = Field(None, description="The exact words where she chose it.")
    unclear_fact: FactKey | None = Field(
        None, description="A fact she tried to give whose value can't be right as typed, e.g. a zip that isn't five digits.")
    office_promised_by: date | None = Field(
        None, description="The day the office told her they would get back by, worked out from today's date in the context.")
    office_promised_quote: str | None = Field(None, description="Her exact words saying so.")
    rewrite_request: str | None = Field(
        None, description="Her exact words asking to change how the waiting draft reads (who it is "
                          "from, voice, tone, length, wording), as opposed to a detail to add.")
    edit_note: str | None = Field(
        None, description="For edit_draft: her exact words to add to the draft, copied from the texts.")
    preference_unclear: bool = False


# An extractor takes the turn's text and what Florence already knows, and returns an Extraction.
Extractor = Callable[[str, dict], Extraction]

SYSTEM = """\
You read text messages that a parent sends to Florence, a service that helps families of \
children with complex medical needs find specialists. Your output is not shown to the parent. \
Code uses it to store facts about the family and to search and rank providers, so a value \
you make up becomes a wrong fact in a child's record or a wrong search. When the texts don't \
say something, leave it empty. An empty field is a good answer; Florence will ask.

The parent is usually tired and typing on a phone: fragments, typos, several short texts \
in a row. The texts of one turn are given together, one per line. You also get what Florence \
already knows (facts on file, the current search, the options she was shown, and whether \
a draft is waiting for her yes) so you can tell a \
correction or a follow-up from something new. Never copy that context into your output; \
only report what this turn's texts say.

intent, the one thing she most wants from this turn:
- find_care: she wants a specialist or provider found.
- change_ranking: she is saying what matters to her in the current search: something is \
required, matters more or less, or doesn't matter.
- explain_ranking: she asks how or why Florence ranked the options.
- pick: she chooses one of the options Florence showed. Set pick_option to that option's \
number from the context ("the first one" is 1; a name matches the option with that name) and \
pick_quote to her words. "the top pick", "your pick" or "the top one" is option 1. If she \
asks to book, make or take an appointment, or to go ahead, while options are showing and \
doesn't say which one, that is still pick: leave pick_option empty. If you can't tell which \
option, leave pick_option empty.
If she replies with just a number, read it against the numbered list in florence_last_text: \
it means that numbered choice (an option to pick, or the thing Florence offered to do).
- approve: she says yes to whatever Florence last offered: sending the draft that is waiting, \
a follow-up, or starting to look for specialists.
- make_checklist: she asks for the starter checklist or to-do list Florence offered.
- edit_draft: a draft is waiting and she wants something added before it goes. Put the words \
to add in edit_note, copied exactly from her texts, without the "add that" lead-in. If she \
wants it changed but doesn't say how ("change it", "I don't like it", "hmm not quite"), it is \
still edit_draft, with edit_note left empty. If she says how it should read instead of what \
to add ("send it as though I wrote it", "not from an assistant", "make it warmer", "less \
formal", "sound more like me"), it is edit_draft with her words copied exactly into \
rewrite_request and edit_note left empty.
- office_promised: a request is out and she tells Florence when the office said they would \
get back ("they said they'd call back by friday", "front desk says end of next week"). Set \
office_promised_by to that date, counted forward from today in the context ("by friday" is \
the coming Friday; "end of next week" is next week's Friday), and office_promised_quote to her \
words. If she gives no day you can pin down ("soon", "at some point"), leave the date empty.
- not_now: she wants to stop or pause.
- smalltalk: thanks, ok, a greeting; nothing to act on.
- other: anything else, including a text that only tells Florence a fact.
A text that asks for care and also states a requirement is find_care, with preferences filled in.

specialty: only when her words point at one of the allowed kinds. A scoliosis or spine or \
bone doctor is pediatric orthopedics; a brace or AFO fitter is orthotics. If you can't tell \
which kind she means, leave it empty. specialty_quote is the words that told you.

facts: things she states about the child or family in this turn. value is the cleaned-up \
value (zip as five digits, age as a number, the plan's name). moved_from is the place the \
family moved from; prior_provider is the name of a doctor or practice the child saw before. \
For insurance_plan, the context lists the plan names Florence knows: if hers is clearly one \
of them misspelled, use that name; if it isn't clearly one of them, keep the name as she \
wrote it. If she gives a value that can't be right as typed (a zip that isn't five digits), \
don't store it and don't repair it: set unclear_fact to that fact's key. \
Skip anything already on file \
with the same value. If she corrects a fact on file, report the new value.

preference_changes, what she says in this turn about how to rank the options. One entry per \
thing she says, and she often says several across separate texts; capture every one. Report \
only what this turn says; code merges it with the preferences already on the search.
- criterion: condition (treats the child's condition), insurance (takes their plan), \
accepting_new (taking new patients), wait (how soon they can be seen), distance (how close), \
parent_notes (what other parents say).
- weight "must": a firm requirement, however she words it ("has to", "only", "needs to", \
"can't be more than", "won't go anywhere that doesn't"). For a must on wait, max_wait_days is \
the limit in whole days: "within 24 hours" or "tomorrow" is 1, "this week" is 7.
- weight "more" or "less": it counts for more or less but isn't a dealbreaker ("sooner is \
better", "soon would be good", "I'd rather not drive far").
- weight "ignore": she says it doesn't matter ("I don't care how far").
- weight "normal": she takes back something she said before.
If you can't tell whether she means a firm requirement or a softer preference, leave that \
entry out and set preference_unclear to true.

Every quote must be copied character for character from this turn's texts, typos included. \
Code checks each quote against the texts and discards anything that doesn't match."""


class ExtractionFailed(Exception):
    """Claude declined or returned nothing usable."""


REWRITE_SYSTEM = """\
You reword an email that a parent is about to send to a doctor's office asking for a new \
patient appointment for their child. She has read the current draft and told you how she \
wants it changed. Do what she asked, and only that.

If she wants it to come from her, write it in the first person as the parent, sign it with \
her first name alone, and do not mention an assistant or Florence anywhere. Write the way a \
real parent writes to a front desk: plain, warm, direct, a person asking for help for her \
kid. Not corporate, not a form letter. Do not make it shorter unless she asked for shorter.

Rules that do not bend:
- Use only what is in the current draft and in <facts>. Do not add symptoms, history, dates, \
urgency, feelings about events, or anything else she has not told us.
- Keep every fact that is in the current draft, with names, plan names and numbers spelled \
exactly as they are there. Keep any note she added, in her words.
- Keep the asks: their next new patient opening, whether they take the plan, and what they \
need from the family.

Reply with the email body only: no subject line, no commentary, plain text."""


class ClaudeExtractor:
    def __init__(self, client: anthropic.Anthropic | None = None) -> None:
        self.client = client or anthropic.Anthropic()

    def __call__(self, text: str, context: dict) -> Extraction:
        response = self.client.beta.messages.parse(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM,
            messages=[{
                "role": "user",
                "content": (
                    f"<known>\n{json.dumps(context, default=str, indent=1)}\n</known>\n\n"
                    f"<texts>\n{text}\n</texts>"
                ),
            }],
            output_format=Extraction,
            output_config={"effort": "low"},        # a short read; Dana is waiting on the reply
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",                    # if a safety filter declines, retry on a fallback model
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise ExtractionFailed(response.stop_reason)
        return response.parsed_output


    def rewrite(self, body: str, instruction: str, parent_name: str, facts: dict[str, str]) -> str:
        """Reword a waiting draft the way she asked. The caller checks the result before it's kept."""
        response = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            system=REWRITE_SYSTEM,
            messages=[{
                "role": "user",
                "content": (
                    f"<parent_first_name>{parent_name}</parent_first_name>\n\n"
                    f"<facts>\n{json.dumps(facts, indent=1)}\n</facts>\n\n"
                    f"<current_draft>\n{body}\n</current_draft>\n\n"
                    f"<her_instruction>\n{instruction}\n</her_instruction>"
                ),
            }],
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if response.stop_reason == "refusal" or not text:
            raise ExtractionFailed(response.stop_reason)
        return text


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def quoted(quote: str | None, text: str) -> bool:
    """Is this quote really in the texts? Case and spacing are forgiven, nothing else."""
    return bool(quote and _norm(quote)) and _norm(quote) in _norm(text)


def verify(ex: Extraction, text: str) -> tuple[Extraction, list[str]]:
    """Drop everything whose quote isn't in the texts. Returns the cleaned extraction and what was dropped."""
    dropped = []
    facts = []
    for fact in ex.facts:
        if quoted(fact.quote, text) and fact.value.strip():
            facts.append(fact)
        else:
            dropped.append(f"fact {fact.key}")
    specialty, specialty_quote = ex.specialty, ex.specialty_quote
    if specialty and not quoted(specialty_quote, text):
        dropped.append("specialty")
        specialty, specialty_quote = None, None
    changes = []
    for change in ex.preference_changes:
        if quoted(change.quote, text):
            changes.append(change)
        else:
            dropped.append(f"preference {change.criterion}")
    pick_option, pick_quote = ex.pick_option, ex.pick_quote
    if pick_option is not None and not quoted(pick_quote, text):
        dropped.append("pick")
        pick_option, pick_quote = None, None
    edit_note = ex.edit_note
    if edit_note is not None and not quoted(edit_note, text):
        dropped.append("edit note")
        edit_note = None
    promised = ex.office_promised_by
    if promised is not None and not quoted(ex.office_promised_quote, text):
        dropped.append("office promised date")
        promised = None
    rewrite_request = ex.rewrite_request
    if rewrite_request is not None and not quoted(rewrite_request, text):
        dropped.append("rewrite request")
        rewrite_request = None
    clean = ex.model_copy(update={
        "pick_option": pick_option, "pick_quote": pick_quote, "edit_note": edit_note,
        "rewrite_request": rewrite_request, "office_promised_by": promised,
        "facts": facts, "specialty": specialty, "specialty_quote": specialty_quote,
        "preference_changes": changes,
    })
    return clean, dropped


def apply_changes(current: dict, changes: list[PreferenceChange]) -> dict:
    """Merge this turn's changes into the preferences on the search. The last word on a criterion wins."""
    lists = {name: [c for c in current.get(name) or []] for name in ("more", "less", "ignore", "must")}
    max_wait = current.get("max_wait_days")
    for change in changes:
        for members in lists.values():
            if change.criterion in members:
                members.remove(change.criterion)
        if change.criterion == "wait":
            max_wait = None
        weight = change.weight
        if weight == "must" and change.criterion == "wait":
            if change.max_wait_days is not None:
                max_wait = change.max_wait_days
                continue
            weight = "more"                  # a must on wait with no number can't be enforced
        if weight == "must" and change.criterion not in ("condition", "insurance", "accepting_new"):
            weight = "more"                  # no hard rule exists for this one yet; count it for more
        if weight != "normal":
            lists[weight].append(change.criterion)
    return {**lists, "max_wait_days": max_wait}
