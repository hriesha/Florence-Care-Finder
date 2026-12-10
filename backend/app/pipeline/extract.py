"""Extraction: turn one messy turn of texts into something code can act on.

Claude reads the turn and fills in a fixed shape. Every value has to come with the exact
words it was read from. Anything whose quote isn't really in the texts is thrown away
before it reaches the database: quoted or missing, never guessed.
"""
import json
import re
from typing import Callable, Literal

import anthropic
from pydantic import BaseModel, Field

MODEL = "claude-opus-5-5"

Intent = Literal["find_care", "change_ranking", "explain_ranking", "pick", "approve", "not_now", "other"]
Specialty = Literal["pediatric orthopedics", "pediatric neurology", "pediatric physical therapy", "orthotics"]
FactKey = Literal["age", "diagnosis", "insurance_plan", "zip"]
Criterion = Literal["condition", "insurance", "accepting_new", "wait", "distance", "parent_notes"]
MustCriterion = Literal["condition", "insurance", "accepting_new"]

CHILD_FACTS = {"age", "diagnosis"}       # about the child; the rest are about the family


class QuotedFact(BaseModel):
    key: FactKey
    value: str
    quote: str = Field(description="The exact words from the texts this value was read from.")


class RankingPreferences(BaseModel):
    more: list[Criterion] = []
    less: list[Criterion] = []
    ignore: list[Criterion] = []
    must: list[MustCriterion] = []
    max_wait_days: int | None = None
    quote: str = Field(description="The exact words from the texts where she said this.")


class Extraction(BaseModel):
    intent: Intent
    specialty: Specialty | None = None
    specialty_quote: str | None = Field(
        None, description="The exact words that say what kind of specialist she wants.")
    facts: list[QuotedFact] = []
    preferences: RankingPreferences | None = None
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
already knows (facts on file, and the current search if there is one) so you can tell a \
correction or a follow-up from something new. Never copy that context into your output; \
only report what this turn's texts say.

intent, the one thing she most wants from this turn:
- find_care: she wants a specialist or provider found.
- change_ranking: she is saying what matters to her in the current search: something is \
required, matters more or less, or doesn't matter.
- explain_ranking: she asks how or why Florence ranked the options.
- pick: she chooses one of the options Florence showed.
- approve: she says yes to sending a draft.
- not_now: she wants to stop or pause.
- other: anything else.
A text that asks for care and also states a requirement is find_care, with preferences filled in.

specialty: only when her words point at one of the allowed kinds. A scoliosis or spine or \
bone doctor is pediatric orthopedics; a brace or AFO fitter is orthotics. If you can't tell \
which kind she means, leave it empty. specialty_quote is the words that told you.

facts: things she states about the child or family in this turn. value is the cleaned-up \
value (zip as five digits, age as a number, the plan's name). Skip anything already on file \
with the same value. If she corrects a fact on file, report the new value.

preferences, how she wants the options ranked. Return the complete updated set: start from \
the current search's preferences in the context and apply what she said.
- must: a firm requirement, however she words it ("has to", "only", "needs to", "won't go \
anywhere that doesn't"). A firm limit on how soon they can see the child goes in \
max_wait_days as whole days, so "within 24 hours" or "tomorrow" is 1 and "this week" is 7.
- more / less: something counts for more or less but isn't a dealbreaker ("sooner is \
better", "I'd rather not drive far").
- ignore: she says it doesn't matter ("I don't care how far").
If you can't tell whether she means a firm requirement or a preference, leave it out of the \
lists and set preference_unclear to true. Leave preferences empty if she says nothing about ranking.

Every quote must be copied character for character from this turn's texts, typos included. \
Code checks each quote against the texts and discards anything that doesn't match."""


class ExtractionFailed(Exception):
    """Claude declined or returned nothing usable."""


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
    preferences = ex.preferences
    if preferences and not quoted(preferences.quote, text):
        dropped.append("preferences")
        preferences = None
    clean = ex.model_copy(update={
        "facts": facts, "specialty": specialty, "specialty_quote": specialty_quote,
        "preferences": preferences,
    })
    return clean, dropped
