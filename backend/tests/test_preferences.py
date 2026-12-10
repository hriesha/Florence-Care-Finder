"""Dana's say over the ranking: weights shift with what matters to her, and a must is a hard line."""
from datetime import date

import pytest

from app.matching.preferences import ASK, DEFAULT_WEIGHTS, Preferences, describe, weights_for
from app.matching.rank import explain, rank, summarize, thread_text
from app.matching.score import score
from test_matching import NEED, OLD, TODAY, part, provider


def test_default_weights_are_untouched_without_preferences():
    assert weights_for(Preferences()) == DEFAULT_WEIGHTS


def test_more_less_and_ignore_shift_weights_and_still_add_to_100():
    w = weights_for(Preferences(more=("wait",), less=("insurance",), ignore=("distance",)))
    assert w["distance"] == 0
    assert w["wait"] > DEFAULT_WEIGHTS["wait"]
    assert w["insurance"] < DEFAULT_WEIGHTS["insurance"]
    assert sum(w.values()) == pytest.approx(100, abs=0.2)


def test_made_up_criterion_is_rejected():
    with pytest.raises(ValueError):
        Preferences(more=("vibes",))
    with pytest.raises(ValueError):
        Preferences(must=("distance",))


def test_what_matters_more_changes_who_wins():
    near_slow = provider(name="Near", next_opening_days=100)
    far_fast = provider(name="Far", lat=47.254, lng=-122.441, next_opening_days=5)
    assert rank(NEED, [near_slow, far_fast], TODAY)[0].provider["name"] == "Far"
    cares_about_distance = Preferences(more=("distance",), ignore=("wait",))
    assert rank(NEED, [near_slow, far_fast], TODAY, prefs=cares_about_distance)[0].provider["name"] == "Near"


def test_ignored_distance_scores_nothing_and_is_not_flagged():
    prefs = Preferences(ignore=("distance",))
    far = score(NEED, provider(lat=47.254, lng=-122.441), TODAY, prefs)
    nowhere = score(NEED, provider(lat=None, lng=None), TODAY, prefs)
    assert far.score == nowhere.score == pytest.approx(100, abs=0.2)
    assert part(far, "distance").max == 0
    assert nowhere.unknowns == []


def test_must_rules_out_a_fresh_no():
    prefs = Preferences(must=("condition",), max_wait_days=1)
    assert score(NEED, provider(subspecialties=["hip dysplasia"], next_opening_days=1), TODAY, prefs) is None
    assert score(NEED, provider(next_opening_days=2), TODAY, prefs) is None
    assert score(NEED, provider(next_opening_days=1), TODAY, prefs).unconfirmed == []


def test_must_keeps_unknown_and_stale_but_flags_them():
    prefs = Preferences(must=("condition",), max_wait_days=1)
    unknown = score(NEED, provider(next_opening_days=None, next_opening_verified_at=None), TODAY, prefs)
    stale = score(NEED, provider(next_opening_days=1, next_opening_verified_at=OLD), TODAY, prefs)
    no_subs = score(NEED, provider(subspecialties=None, next_opening_days=0), TODAY, prefs)
    assert unknown.unconfirmed == ["Don't know how long the wait is"]
    assert "last checked Mar 2025" in stale.unconfirmed[0]
    assert no_subs.unconfirmed == ["Don't know which conditions they focus on"]


def test_confirmed_musts_rank_above_unconfirmed_even_with_a_lower_score():
    prefs = Preferences(must=("condition",), max_wait_days=1, ignore=("distance",))
    confirmed = provider(name="Confirmed", next_opening_days=1, accepting_new=None,
                         accepting_new_verified_at=None, note_sentiment=-1.0)
    maybe = provider(name="Maybe", next_opening_days=None, next_opening_verified_at=None)
    out = provider(name="Out", next_opening_days=30)
    ranked = rank(NEED, [maybe, out, confirmed], TODAY, prefs=prefs)
    assert [m.provider["name"] for m in ranked] == ["Confirmed", "Maybe"]
    assert "Can't confirm a must: Don't know how long the wait is" in explain(ranked[1])
    assert summarize(ranked, prefs).startswith("1 meet your musts")


def test_summary_is_honest_when_nobody_can_be_confirmed():
    prefs = Preferences(max_wait_days=1)
    maybe = rank(NEED, [provider(next_opening_days=None, next_opening_verified_at=None)], TODAY, prefs=prefs)
    assert "No one I can confirm" in summarize(maybe, prefs)
    assert "within 24 hours" in summarize(maybe, prefs)
    none = rank(NEED, [provider(next_opening_days=9)], TODAY, prefs=prefs)
    assert none == []
    assert "No one meets your musts" in summarize(none, prefs)


def test_describe_tells_dana_the_order_and_that_she_can_change_it():
    text = describe()
    assert text.index("Treats the condition") < text.index("How close they are")
    assert "matters more or less to you" in text
    text = describe(Preferences(must=("condition",), max_wait_days=1, ignore=("distance",)))
    assert "Must have: treats the condition; can see you within 24 hours." in text
    assert "Not counting: how close they are." in text


def test_preferences_load_from_a_plain_dict():
    prefs = Preferences.from_dict({"must": ["condition"], "max_wait_days": 1, "ignore": ["distance"]})
    assert prefs == Preferences(must=("condition",), max_wait_days=1, ignore=("distance",))


def test_default_reply_is_suggestions_first_then_one_short_question():
    ranked = rank(NEED, [provider(name="Top"), provider(name="Second", next_opening_days=80)], TODAY)
    text = thread_text(ranked, link="https://florence.example/s/1")
    blocks = text.split("\n\n")
    assert blocks[0] == "Top picks:"
    assert blocks[1] == "1. Top\n   Lists neuromuscular scoliosis\n   Takes Fernleaf Health PPO"
    assert all(block.count("\n") <= 2 for block in blocks)   # never more than two lines under a name
    assert blocks[2].startswith("2. Second\n")
    assert blocks[3] == "All 2, with details:\nhttps://florence.example/s/1"
    assert blocks[-1] == "Reply with a number to pick one.\n" + ASK
    assert "of 100" not in text and "/100" not in text      # no weights or scores in the thread
    assert max(len(line) for line in text.split("\n")) < 60  # short lines, easy to skim


def test_reply_after_she_states_preferences_confirms_them_instead_of_asking_again():
    prefs = Preferences(must=("condition",), max_wait_days=1, ignore=("distance",))
    ranked = rank(NEED, [provider(next_opening_days=1)], TODAY, prefs=prefs)
    text = thread_text(ranked, prefs)
    assert ASK not in text
    assert "must: treats the condition; must: can see you within 24 hours; not counting how close they are" in text


def test_reply_leads_with_the_bad_news_when_no_must_can_be_confirmed():
    prefs = Preferences(max_wait_days=1)
    ranked = rank(NEED, [provider(next_opening_days=None, next_opening_verified_at=None)], TODAY, prefs=prefs)
    text = thread_text(ranked, prefs)
    assert text.startswith("No one I can confirm")
    assert "Don't know how long the wait is" in text
    assert "Closest I have:" in text and "Top pick" not in text


def test_match_as_dict_carries_the_breakdown_for_the_dropdown():
    d = score(NEED, provider(accepted_plans=None, accepted_plans_verified_at=None), TODAY).as_dict()
    assert d["name"] == "Testwick Pediatric Orthopedics"
    assert {b["criterion"] for b in d["breakdown"]} == set(DEFAULT_WEIGHTS)
    assert all({"points", "max", "reason", "status"} <= set(b) for b in d["breakdown"])
    assert d["unknowns"][0]["field"] == "accepted_plans"
