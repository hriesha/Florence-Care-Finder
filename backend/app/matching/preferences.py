"""What matters to this parent. Starts from Florence's default weights and bends to what she says.

Dana gets suggestions first, ranked with the defaults, plus one short question. If she says
something matters more, less or not at all, the weights shift. If she names a hard requirement
it becomes a must: a provider that fails it is left off the list. She never has to read the
weights; they sit behind each suggestion for when she wants to look.
"""
from dataclasses import dataclass

# Florence's default: max points per criterion, adding up to 100.
DEFAULT_WEIGHTS = {
    "condition": 30,
    "insurance": 30,
    "accepting_new": 15,
    "wait": 10,
    "distance": 10,
    "parent_notes": 5,
}
LABELS = {
    "condition": "treats the condition",
    "insurance": "takes your insurance",
    "accepting_new": "taking new patients",
    "wait": "how soon they can see you",
    "distance": "how close they are",
    "parent_notes": "what other parents say",
}
CAN_BE_MUST = ("condition", "insurance", "accepting_new")   # a must on wait uses max_wait_days


@dataclass(frozen=True)
class Preferences:
    more: tuple[str, ...] = ()        # matters more to her: weight doubles
    less: tuple[str, ...] = ()        # matters less: weight halves
    ignore: tuple[str, ...] = ()      # doesn't matter: weight is zero
    must: tuple[str, ...] = ()        # hard requirements, however she words them
    max_wait_days: int | None = None  # hard requirement: an opening within this many days

    def __post_init__(self) -> None:
        for name in (*self.more, *self.less, *self.ignore):
            if name not in DEFAULT_WEIGHTS:
                raise ValueError(f"unknown criterion: {name}")
        for name in self.must:
            if name not in CAN_BE_MUST:
                raise ValueError(f"can't be a must: {name}")
        if self.max_wait_days is not None and self.max_wait_days < 0:
            raise ValueError("max_wait_days can't be negative")

    @classmethod
    def from_dict(cls, data: dict) -> "Preferences":
        return cls(
            more=tuple(data.get("more") or ()),
            less=tuple(data.get("less") or ()),
            ignore=tuple(data.get("ignore") or ()),
            must=tuple(data.get("must") or ()),
            max_wait_days=data.get("max_wait_days"),
        )


    def to_dict(self) -> dict:
        return {"more": list(self.more), "less": list(self.less), "ignore": list(self.ignore),
                "must": list(self.must), "max_wait_days": self.max_wait_days}


def weights_for(prefs: Preferences) -> dict[str, float]:
    """Default weights, doubled, halved or zeroed by what she said, then scaled back to 100."""
    raw = {}
    for name, weight in DEFAULT_WEIGHTS.items():
        if name in prefs.ignore:
            weight = 0
        elif name in prefs.more:
            weight *= 2
        elif name in prefs.less:
            weight /= 2
        raw[name] = weight
    total = sum(raw.values())
    if total == 0:
        return dict.fromkeys(raw, 0.0)
    return {name: round(weight * 100 / total, 1) for name, weight in raw.items()}


def _wait_text(days: int) -> str:
    return "within 24 hours" if days <= 1 else f"within {days} days"


def must_texts(prefs: Preferences) -> list[str]:
    texts = [LABELS[name] for name in prefs.must]
    if prefs.max_wait_days is not None:
        texts.append(f"can see you {_wait_text(prefs.max_wait_days)}")
    return texts


# The one question that goes under a default shortlist.
ASK = "Or tell me what matters most: sooner, closer, a must."


def ranked_for(prefs: Preferences) -> str | None:
    """One line confirming what she asked for, or None if she hasn't asked for anything."""
    bits = [f"must: {text}" for text in must_texts(prefs)]
    bits += [f"{LABELS[n]} counts more" for n in prefs.more]
    bits += [f"{LABELS[n]} counts less" for n in prefs.less]
    bits += [f"not counting {LABELS[n]}" for n in prefs.ignore]
    return "Ranked your way (" + "; ".join(bits) + ")." if bits else None


def describe(prefs: Preferences = Preferences()) -> str:
    """The full picture, only for when Dana asks how Florence ranks. Too long to send unasked."""
    weights = weights_for(prefs)
    counted = sorted((n for n in weights if weights[n] > 0), key=lambda n: -weights[n])
    lines = []
    musts = must_texts(prefs)
    if musts:
        lines.append("Must have: " + "; ".join(musts) + ".")
    lines.append("Then I rank by, most important first:" if musts
                 else "Here's how I rank, most important first:")
    lines.append("")
    lines += [f"{i}. {LABELS[n].capitalize()} ({weights[n]:g} of 100)" for i, n in enumerate(counted, 1)]
    skipped = [LABELS[n] for n in weights if weights[n] == 0]
    if skipped:
        lines.append("Not counting: " + "; ".join(skipped) + ".")
    lines.append("")
    lines.append("Tell me if something matters more or less to you, or is a must.")
    return "\n".join(lines)
