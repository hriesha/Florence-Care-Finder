"""Seed synthetic data: one family, ~40 providers with stale and missing fields. No real people.

Deterministic: fixed random seed, fixed ids, and dates counted back from ANCHOR instead of today.
Idempotent: every row is an upsert on its fixed id, so a second run changes nothing.
"""
import random
import uuid
from datetime import date, datetime, timedelta, timezone

from app.store import seeding
from app.store.db import connect

RANDOM_SEED = 7
ANCHOR = date(2026, 12, 10)            # "today" for the seed; verified_at dates count back from here
STALE_BEFORE = ANCHOR - timedelta(days=365)
SOURCE = "synthetic:seed-v1"
NAMESPACE = uuid.UUID("f10e7ce0-0000-4000-8000-000000000001")


def fixed_id(*parts: object) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, ":".join(str(p) for p in parts))


# Family ---------------------------------------------------------------

DANA_PLAN = "Fernleaf Health PPO"
FAMILY = {
    "id": fixed_id("family", "dana"),
    "parent_name": "Dana",
    "phone": "+12065550199",           # 555-01xx is reserved for fiction
    "tz": "America/Los_Angeles",
}
SAM = {"id": fixed_id("child", "sam"), "family_id": FAMILY["id"], "first_name": "Sam"}

# Where the family moved from. Hand-written, so the 40 Seattle rows below don't shift.
PRIOR_ORTHO = "Emberwillow Pediatric Orthopedics"   # made up; in the directory as a Spokane provider
SPOKANE = [
    (PRIOR_ORTHO, "pediatric orthopedics",
     ["neuromuscular scoliosis", "hip dysplasia"], [DANA_PLAN, "Larkspur Family Plan"]),
    ("Stonecurlew Child Neurology Clinic", "pediatric neurology",
     ["cerebral palsy", "spasticity management"], [DANA_PLAN]),
    ("Fiddlewren Kids PT", "pediatric physical therapy", ["cerebral palsy", "gait training"], None),
]


def spokane_providers() -> list[dict]:
    rows = []
    for i, (name, specialty, subs, plans) in enumerate(SPOKANE):
        slug = name.lower().replace(" ", "-")
        checked = ANCHOR - timedelta(days=120)
        rows.append({
            "id": fixed_id("provider", name), "name": name, "specialty": specialty, "subspecialties": subs,
            "lat": 47.651 + i * 0.004, "lng": -117.427 - i * 0.004,
            "address": f"{300 + i * 110} Basalt Way, Spokane, WA 99204",
            "email": f"frontdesk@{slug}.example.com", "phone": f"+1509555{150 + i:04d}",
            "accepted_plans": plans, "accepted_plans_verified_at": checked if plans is not None else None,
            "accepting_new": True, "accepting_new_verified_at": checked,
            "next_opening_days": None, "next_opening_verified_at": None,
            "source": SOURCE,
        })
    return rows


# What Florence says after sign-up: the same words the live app would produce from these facts.
WELCOME = (
    "Thanks Dana, I've saved that.\n\n"
    f"I looked up {PRIOR_ORTHO}.\n"
    "They're pediatric orthopedics, with a focus on neuromuscular scoliosis and hip dysplasia.\n\n"
    "What should I start with?\n\n"
    "1. Find a specialist like them near you\n"
    "2. Make a starter checklist for Sam\n\n"
    "Reply 1 or 2."
)

# Facts need a source, so the profile comes from two texts Dana "sent" when she signed up.
# The family just moved from Spokane, so she knows no providers in Seattle.
_SIGNED_UP = datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc)
_SIGNUP_TURN = fixed_id("turn", "signup")       # already read, so the turn worker leaves these alone
MESSAGES = {
    "intro": {
        "id": fixed_id("message", "intro"),
        "family_id": FAMILY["id"],
        "direction": "in",
        "body": (
            "hi this is dana. my son sam is 7, he has cerebral palsy with neuromuscular scoliosis. "
            f"we're on {DANA_PLAN} and live in 98115"
        ),
        "turn_id": _SIGNUP_TURN,
        "received_at": _SIGNED_UP,
    },
    "move": {
        "id": fixed_id("message", "move"),
        "family_id": FAMILY["id"],
        "direction": "in",
        "body": (
            "we just moved here from spokane so i don't know any doctors in seattle yet. "
            f"sam's old orthopedist was {PRIOR_ORTHO} over there"
        ),
        "turn_id": _SIGNUP_TURN,
        "received_at": _SIGNED_UP + timedelta(seconds=40),
    },
    "welcome": {
        "id": fixed_id("message", "welcome"),
        "family_id": FAMILY["id"],
        "direction": "out",
        "body": WELCOME,
        "turn_id": _SIGNUP_TURN,
        "received_at": _SIGNED_UP + timedelta(seconds=50),
    },
}
# key, value, which message, exact quote from it, belongs to Sam (else the family)
FACTS = [
    ("age", "7", "intro", "sam is 7", True),
    ("diagnosis", "cerebral palsy with neuromuscular scoliosis", "intro",
     "cerebral palsy with neuromuscular scoliosis", True),
    ("insurance_plan", DANA_PLAN, "intro", f"we're on {DANA_PLAN}", False),
    ("zip", "98115", "intro", "live in 98115", False),
    ("moved_from", "Spokane", "move", "just moved here from spokane", False),
    ("known_local_providers", "none", "move", "i don't know any doctors in seattle yet", False),
    ("prior_provider", PRIOR_ORTHO, "move", f"sam's old orthopedist was {PRIOR_ORTHO}", True),
]

# Providers ------------------------------------------------------------

PLANS = [
    DANA_PLAN,
    "Fernleaf Health HMO",
    "Tidewater Mutual Select",
    "Larkspur Family Plan",
    "Pinecrest Community Plan",
]

# specialty -> (how many, name suffixes, subspecialties)
SPECIALTIES = {
    "pediatric orthopedics": (
        12,
        ["Pediatric Orthopedics", "Children's Bone & Spine", "Kids Orthopedic Clinic"],
        ["neuromuscular scoliosis", "idiopathic scoliosis", "hip dysplasia",
         "gait abnormalities", "limb differences", "sports injuries"],
    ),
    "pediatric neurology": (
        10,
        ["Pediatric Neurology", "Child Neurology Clinic", "Kids Neuro Care"],
        ["cerebral palsy", "epilepsy", "spasticity management",
         "neuromuscular disorders", "developmental delay"],
    ),
    "pediatric physical therapy": (
        10,
        ["Pediatric Physical Therapy", "Kids PT", "Children's Therapy Studio"],
        ["cerebral palsy", "gait training", "post-surgical rehab",
         "aquatic therapy", "serial casting"],
    ),
    "orthotics": (
        8,
        ["Orthotics & Bracing", "Pediatric Orthotics", "Brace Lab"],
        ["scoliosis bracing", "ankle-foot orthoses", "custom seating", "cranial helmets"],
    ),
}

# Made-up words, one per provider. Practices only, no clinician names.
NAME_WORDS = [
    "Thistlewood", "Marrowbrook", "Quillfeather", "Saltmeadow", "Wrenhollow", "Driftlark",
    "Mossgate", "Pebblewick", "Cinderpine", "Otterbank", "Kelpwright", "Heronsgate",
    "Tamarack Row", "Foxglove Ferry", "Lanternfish", "Brambledown", "Gullwing Cove",
    "Hazelmere", "Inkberry", "Juncoe", "Larchlight", "Minnowbrook", "Nettlefold",
    "Oystercatch", "Plumthicket", "Quietwater", "Rookfield", "Sorrelstone", "Teaselwick",
    "Umberfall", "Vetchley", "Willowmote", "Yarrowby", "Alderquay", "Birchlantern",
    "Cloudberry", "Dunlin Point", "Elderwake", "Fernshadow", "Goldenmoss",
]
STREET_WORDS = ["Sparrowhawk", "Tidepool", "Lichen", "Madrona Bluff", "Salmonberry", "Foghorn"]

# zip, city, lat, lng, weight. Closer to Dana (98115) is more common.
AREAS = [
    ("98115", "Seattle", 47.685, -122.297, 5),
    ("98105", "Seattle", 47.661, -122.290, 5),
    ("98103", "Seattle", 47.672, -122.342, 4),
    ("98122", "Seattle", 47.609, -122.297, 4),
    ("98109", "Seattle", 47.632, -122.345, 3),
    ("98133", "Shoreline", 47.740, -122.343, 3),
    ("98033", "Kirkland", 47.677, -122.193, 3),
    ("98004", "Bellevue", 47.616, -122.205, 3),
    ("98052", "Redmond", 47.680, -122.121, 2),
    ("98055", "Renton", 47.447, -122.202, 2),
    ("98201", "Everett", 47.988, -122.200, 1),
    ("98402", "Tacoma", 47.254, -122.441, 1),
]

# sentiment -> synthetic parent notes
NOTES = {
    1: [
        "Front desk called back the same day. Rare.",
        "They read the records before we walked in, so no repeating the whole history.",
        "Exam room fit the wheelchair with space to spare.",
        "Never felt rushed. All my questions got answered.",
        "They sorted the insurance paperwork without me chasing them.",
        "Talked to my kid directly, not over his head.",
        "Easy parking and a ramp right at the door.",
    ],
    0: [
        "Fine visit. Parking garage is pricey.",
        "Good care, but the portal is confusing.",
        "Waited 30 minutes past our slot. The visit itself was thorough.",
        "Had to fax the referral twice before it showed up.",
        "Appointments are weekday mornings only.",
    ],
    -1: [
        "Took three calls to get a callback.",
        "Told us they took our plan, then billed out of network.",
        "First opening was months out, and they cancelled once.",
        "Felt rushed. Ten minutes and out.",
        "Elevator was broken and nobody warned us.",
    ],
}


def verified(rng: random.Random) -> date:
    """About one in three checks is over a year old."""
    days = rng.randint(400, 900) if rng.random() < 0.33 else rng.randint(5, 300)
    return ANCHOR - timedelta(days=days)


def build_providers(rng: random.Random) -> tuple[list[dict], list[dict]]:
    providers, notes = [], []
    words = iter(NAME_WORDS)
    n = 0
    for specialty, (count, suffixes, subs) in SPECIALTIES.items():
        for i in range(count):
            name = f"{next(words)} {rng.choice(suffixes)}"
            pid = fixed_id("provider", name)
            slug = name.lower().replace("'", "").replace("&", "and").replace(" ", "-")
            zip_code, city, lat, lng = rng.choices(AREAS, weights=[a[4] for a in AREAS])[0][:4]

            subspecialties = sorted(rng.sample(subs, rng.randint(1, 3)))
            if rng.random() < 0.1:
                subspecialties = None

            # NULL = unknown, [] = office lists no plans
            roll = rng.random()
            if roll < 0.2:
                plans = None
            elif roll < 0.27:
                plans = []
            else:
                plans = sorted(rng.sample(PLANS, rng.randint(1, 4)))

            accepting = None if rng.random() < 0.25 else rng.random() < 0.7
            opening = None if accepting is False or rng.random() < 0.3 else rng.randint(3, 120)

            providers.append({
                "id": pid,
                "name": name,
                "specialty": specialty,
                "subspecialties": subspecialties,
                "lat": round(lat + rng.uniform(-0.012, 0.012), 5),
                "lng": round(lng + rng.uniform(-0.012, 0.012), 5),
                "address": f"{rng.randint(100, 9900)} {rng.choice(STREET_WORDS)} Way, {city}, WA {zip_code}",
                "email": f"frontdesk@{slug}.example.com",
                "phone": f"+1206555{100 + n:04d}",
                "accepted_plans": plans,
                "accepted_plans_verified_at": None if plans is None else verified(rng),
                "accepting_new": accepting,
                "accepting_new_verified_at": None if accepting is None else verified(rng),
                "next_opening_days": opening,
                "next_opening_verified_at": None if opening is None else verified(rng),
                "source": SOURCE,
            })

            for j in range(rng.randint(2, 4)):
                sentiment = rng.choices([1, 0, -1], weights=[5, 3, 2])[0]
                notes.append({
                    "id": fixed_id("note", name, j),
                    "provider_id": pid,
                    "note": rng.choice(NOTES[sentiment]),
                    "sentiment": sentiment,
                    "created_at": datetime.combine(
                        ANCHOR - timedelta(days=rng.randint(10, 700)),
                        datetime.min.time(), tzinfo=timezone.utc),
                })
            n += 1
    return providers, notes


def main() -> None:
    rng = random.Random(RANDOM_SEED)
    providers, notes = build_providers(rng)

    with connect() as conn:
        seeding.upsert_family(conn, FAMILY)
        seeding.upsert_child(conn, SAM)
        for message in MESSAGES.values():
            seeding.insert_message(conn, message)
        for key, value, source, quote, about_sam in FACTS:
            message = MESSAGES[source]
            assert quote in message["body"], f"quote for {key} is not in the {source} text"
            seeding.insert_fact(conn, {
                "id": fixed_id("fact", key),
                "family_id": FAMILY["id"],
                "child_id": SAM["id"] if about_sam else None,
                "key": key,
                "value": value,
                "source_message_id": message["id"],
                "source_quote": quote,
            })
        for p in providers + spokane_providers():
            seeding.upsert_provider(conn, p)
        for note in notes:
            seeding.upsert_provider_note(conn, note)
        s = seeding.seed_summary(conn, SOURCE, STALE_BEFORE)

    print(f"seeded family: Dana + Sam, new to Seattle from Spokane, {len(FACTS)} facts")
    print(f"seeded {s['providers']} providers, {s['notes']} notes")
    for specialty, count in s["by_specialty"].items():
        print(f"  {count:>2}  {specialty}")
    print(f"unknown: plans {s['plans_unknown']}, accepting_new {s['accepting_unknown']}, "
          f"next_opening {s['opening_unknown']}")
    print(f"stale (checked before {STALE_BEFORE}): {s['stale']} providers")


if __name__ == "__main__":
    main()
