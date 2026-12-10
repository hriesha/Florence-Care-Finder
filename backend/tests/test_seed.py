"""The seed is the demo's whole world, so check it stays fake, gappy and repeatable."""
import random

from app.store import seeding
from app.store.db import connect

import seed


def build():
    return seed.build_providers(random.Random(seed.RANDOM_SEED))


def test_same_seed_gives_same_rows():
    assert build() == build()


def test_forty_providers_across_four_specialties():
    providers, notes = build()
    assert len(providers) == 40
    assert len({p["id"] for p in providers}) == 40
    assert len({p["name"] for p in providers}) == 40
    assert {p["specialty"] for p in providers} == set(seed.SPECIALTIES)
    noted = {n["provider_id"] for n in notes}
    assert all(p["id"] in noted for p in providers)


def test_some_fields_are_unknown_and_some_are_stale():
    providers, _ = build()
    for field in ("accepted_plans", "accepting_new", "next_opening_days"):
        unknown = [p for p in providers if p[field] is None]
        assert 0 < len(unknown) < len(providers), field
    dates = [p[f] for p in providers for f in (
        "accepted_plans_verified_at", "accepting_new_verified_at", "next_opening_verified_at")
        if p[f] is not None]
    assert any(d < seed.STALE_BEFORE for d in dates)
    assert any(d >= seed.STALE_BEFORE for d in dates)


def test_unknown_field_has_no_verified_date():
    providers, _ = build()
    for p in providers:
        if p["accepted_plans"] is None:
            assert p["accepted_plans_verified_at"] is None
        if p["accepting_new"] is None:
            assert p["accepting_new_verified_at"] is None
        if p["next_opening_days"] is None:
            assert p["next_opening_verified_at"] is None


def test_contact_details_are_fake():
    providers, _ = build()
    for p in providers + [seed.FAMILY]:
        assert p["phone"].startswith("+12065550"), p["phone"]   # 555-01xx, reserved for fiction
    assert all(p["email"].endswith(".example.com") for p in providers)


def test_every_fact_quotes_its_source_text():
    for key, _value, source, quote, _about_sam in seed.FACTS:
        assert quote in seed.MESSAGES[source]["body"], key


def test_dana_is_new_to_seattle_and_knows_no_local_providers():
    facts = {key: (value, source) for key, value, source, _quote, _sam in seed.FACTS}
    assert facts["moved_from"] == ("Spokane", "move")
    assert facts["known_local_providers"][0] == "none"
    # Sam's old orthopedist is history, not one of the 40 Seattle options.
    providers, _ = build()
    assert facts["prior_provider"][0] not in {p["name"] for p in providers}


def test_running_twice_changes_nothing(database):
    def summary():
        with connect() as conn:
            return seeding.seed_summary(conn, seed.SOURCE, seed.STALE_BEFORE)

    first = summary()               # the session fixture already seeded once
    seed.main()
    assert summary() == first
    assert first["providers"] == 40 + len(seed.SPOKANE)


def test_the_old_doctor_is_in_the_directory_but_far_from_seattle():
    spokane = {p["name"]: p for p in seed.spokane_providers()}
    prior = spokane[seed.PRIOR_ORTHO]
    assert prior["specialty"] == "pediatric orthopedics" and "neuromuscular scoliosis" in prior["subspecialties"]
    assert all(p["address"].endswith("Spokane, WA 99204") and p["phone"].startswith("+15095550") for p in spokane.values())
    assert seed.PRIOR_ORTHO in seed.WELCOME and "1. Find a specialist like them near you" in seed.WELCOME
