"""Ranking rules: unknown is never a yes or a no, stale counts for less, and every score explains itself."""
from datetime import date

from app.matching.rank import explain, need_from_facts, rank
from app.matching.score import WEIGHTS, Need, score

TODAY = date(2026, 12, 10)
FRESH = date(2026, 9, 1)
OLD = date(2025, 3, 1)
PLAN = "Fernleaf Health PPO"
NEED = Need("pediatric orthopedics", "cerebral palsy with neuromuscular scoliosis", PLAN, "98115")


def provider(**over) -> dict:
    """A perfect match unless a test says otherwise."""
    p = {
        "name": "Testwick Pediatric Orthopedics",
        "specialty": "pediatric orthopedics",
        "subspecialties": ["neuromuscular scoliosis"],
        "lat": 47.685, "lng": -122.297,
        "accepted_plans": [PLAN], "accepted_plans_verified_at": FRESH,
        "accepting_new": True, "accepting_new_verified_at": FRESH,
        "next_opening_days": 10, "next_opening_verified_at": FRESH,
        "note_count": 3, "note_sentiment": 1.0,
    }
    p.update(over)
    return p


def part(match, criterion):
    return next(p for p in match.breakdown if p.criterion == criterion)


def test_weights_add_up_to_100_and_a_perfect_match_gets_all_of_it():
    assert sum(WEIGHTS.values()) == 100
    m = score(NEED, provider(), TODAY)
    assert m.score == 100
    assert m.unknowns == []


def test_score_is_the_sum_of_its_breakdown():
    m = score(NEED, provider(accepted_plans=None, next_opening_days=75), TODAY)
    assert m.score == round(sum(p.points for p in m.breakdown), 1)
    assert all(p.reason for p in m.breakdown)


def test_unknown_plan_sits_between_yes_and_no_and_is_listed():
    yes = score(NEED, provider(), TODAY)
    unknown = score(NEED, provider(accepted_plans=None, accepted_plans_verified_at=None), TODAY)
    no = score(NEED, provider(accepted_plans=["Tidewater Mutual Select"]), TODAY)
    assert no.score < unknown.score < yes.score
    assert part(unknown, "insurance").status == "unknown"
    assert [u["field"] for u in unknown.unknowns] == ["accepted_plans"]


def test_stale_yes_counts_for_less_and_says_when_it_was_checked():
    fresh = score(NEED, provider(), TODAY)
    stale = score(NEED, provider(accepted_plans_verified_at=OLD), TODAY)
    assert stale.score < fresh.score
    ins = part(stale, "insurance")
    assert ins.status == "stale"
    assert "Mar 2025" in ins.reason
    assert stale.unknowns[0]["verified_at"] == "2025-03-01"


def test_stale_no_is_not_treated_as_a_firm_no():
    firm = score(NEED, provider(accepting_new=False), TODAY)
    stale = score(NEED, provider(accepting_new=False, accepting_new_verified_at=OLD), TODAY)
    assert part(firm, "accepting_new").points == 0
    assert part(stale, "accepting_new").points > 0


def test_office_listing_no_plans_is_unknown_not_a_no():
    m = score(NEED, provider(accepted_plans=[]), TODAY)
    assert part(m, "insurance").status == "unknown"
    assert part(m, "insurance").points > 0


def test_missing_family_facts_show_up_as_unknowns():
    need = need_from_facts({"diagnosis": "cerebral palsy"}, "pediatric orthopedics")
    assert need.plan is None and need.zip is None
    m = score(need, provider(), TODAY)
    assert {u["field"] for u in m.unknowns} >= {"accepted_plans", "location"}


def test_condition_match_is_read_from_the_diagnosis():
    hit = score(NEED, provider(), TODAY)
    miss = score(NEED, provider(subspecialties=["hip dysplasia"]), TODAY)
    unknown = score(NEED, provider(subspecialties=None), TODAY)
    assert part(miss, "condition").points < part(unknown, "condition").points < part(hit, "condition").points


def test_rank_puts_best_first_and_skips_other_specialties():
    providers = [
        provider(name="B", accepted_plans=None, accepted_plans_verified_at=None),
        provider(name="A"),
        provider(name="C", specialty="orthotics"),
    ]
    ranked = rank(NEED, providers, TODAY)
    assert [m.provider["name"] for m in ranked] == ["A", "B"]


def test_tie_goes_to_the_provider_we_know_more_about():
    unsure = provider(name="A unsure", accepting_new_verified_at=OLD)   # loses 5 to a stale check
    known = provider(name="B known", next_opening_days=40)              # loses 5 to a longer wait
    a, b = score(NEED, unsure, TODAY), score(NEED, known, TODAY)
    assert a.score == b.score == 95
    assert [m.provider["name"] for m in rank(NEED, [unsure, known], TODAY)] == ["B known", "A unsure"]


def test_explain_says_why_what_to_watch_and_what_is_not_known():
    m = score(NEED, provider(accepting_new=False, next_opening_days=None,
                             next_opening_verified_at=None), TODAY)
    text = explain(m)
    assert "Why: Lists neuromuscular scoliosis" in text
    assert "Watch out: Not taking new patients" in text
    assert "Not sure: Don't know how long the wait is" in text
