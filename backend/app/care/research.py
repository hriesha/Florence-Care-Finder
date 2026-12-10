"""Background research from what Dana has already said. All of it is directory lookups: no
model call, nothing invented. If the old doctor isn't in the directory, Florence says so."""
import psycopg

from app.matching.geo import ZIP_CENTRES, miles_between
from app.matching.score import MAX_MILES
from app.store import providers

OFFER = "Should I start looking for a specialist like them near you?"
OFFER_PLAIN = "Should I start looking for specialists near you?"
OFFER_CHECKLIST = "I can also put together a starter checklist for getting {child} set up here; just say checklist."

# Specialties families with these words in a diagnosis commonly need. Shown as "you may also
# need", never as a fact about this child.
OFTEN_NEEDED = {
    "cerebral palsy": ["pediatric neurology", "pediatric physical therapy", "orthotics"],
    "scoliosis": ["pediatric orthopedics", "orthotics"],
}


def prior_provider(conn: psycopg.Connection, known: dict[str, str]) -> dict | None:
    """The child's previous doctor, if Dana named one and the directory has them."""
    name = known.get("prior_provider")
    return providers.find_by_name(conn, name) if name else None


def offer_text(parent_name: str, child_name: str | None, known: dict[str, str], prior: dict | None) -> str:
    """Florence's reply once she knows the family's background: what she found, then one offer."""
    child = child_name or "your child"
    lines = [f"Thanks {parent_name}, I've saved that."]
    if prior:
        focus = prior.get("subspecialties") or []
        found = f"I looked up {prior['name']}: {prior['specialty']}"
        found += f", with a focus on {' and '.join(focus)}." if focus else "."
        lines += [found, OFFER]
    elif known.get("prior_provider"):
        lines += [f"I couldn't find {known['prior_provider']} in my directory, so I can't match their focus yet.",
                  OFFER_PLAIN]
    else:
        lines.append(OFFER_PLAIN)
    lines.append(OFFER_CHECKLIST.format(child=child))
    return "\n".join(lines)


def nearby(conn: psycopg.Connection, specialty: str, home_zip: str | None) -> list[dict]:
    """Providers in a specialty inside the family's area (or all of them if we can't place the family)."""
    home = ZIP_CENTRES.get(home_zip or "")
    rows = providers.providers_by_specialty(conn, specialty)
    if home is None:
        return rows
    return [p for p in rows if p["lat"] is None or p["lng"] is None
            or miles_between(home, (p["lat"], p["lng"])) <= MAX_MILES]


def likely_specialties(diagnosis: str | None) -> list[str]:
    found = []
    for words, specialties in OFTEN_NEEDED.items():
        if diagnosis and words in diagnosis.lower():
            found += [s for s in specialties if s not in found]
    return found
