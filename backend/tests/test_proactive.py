"""Florence does the legwork from what Dana already said: looks up the old doctor, offers to start,
and builds a checklist only when asked."""
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import seed
from app.care import checklist, research
from app.main import app
from app.matching.rank import need_from_facts, rank
from app.pipeline.extract import Extraction, QuotedFact
from app.pipeline.router import handle_turn
from app.store import care_requests, checklists, drafts, facts, messages
from app.store.providers import providers_by_specialty
from test_pipeline import T0, TODAY, family, say, scripted  # noqa: F401

client = TestClient(app)
PRIOR = seed.PRIOR_ORTHO


@pytest.fixture
def moved(conn, family):  # noqa: F811
    """Dana's family, having also said where they moved from and who Sam saw there."""
    mid = messages.add_message(conn, family["id"], "in", f"we moved from spokane, sam saw {PRIOR}",
                               turn_id=uuid.uuid4(), received_at=T0 - timedelta(hours=1))
    facts.set_fact(conn, family["id"], None, "moved_from", "Spokane", mid, "we moved from spokane")
    facts.set_fact(conn, family["id"], family["child_id"], "prior_provider", PRIOR, mid, f"sam saw {PRIOR}")
    facts.set_fact(conn, family["id"], family["child_id"], "age", "7", mid, "sam")
    conn.commit()
    return family


def turn(conn, fam, text, extraction, minutes=0):
    return handle_turn(conn, say(conn, fam, text, at=T0 + timedelta(minutes=minutes)), scripted(extraction), TODAY)


def test_seeded_welcome_is_exactly_what_the_live_app_would_say(conn):
    known = facts.current_facts(conn, seed.FAMILY["id"], seed.SAM["id"])
    assert research.offer_text("Dana", "Sam", known, research.prior_provider(conn, known)) == seed.WELCOME


def test_naming_the_old_doctor_gets_research_and_an_offer_not_a_shrug(conn, family):  # noqa: F811
    ex = Extraction(intent="other", facts=[
        QuotedFact(key="moved_from", value="Spokane", quote="moved from spokane"),
        QuotedFact(key="prior_provider", value="Emberwillow", quote="he saw emberwillow there")])
    reply = turn(conn, family, "we just moved from spokane, he saw emberwillow there", ex)
    assert f"I looked up {PRIOR}.\nThey're pediatric orthopedics, with a focus on neuromuscular scoliosis and hip dysplasia." in reply
    assert reply.endswith("What should I start with?\n\n1. Find a specialist like them near you\n"
                          "2. Make a starter checklist for Sam\n\nReply 1 or 2.")
    assert care_requests.open_request(conn, family["id"]) is None        # offered, not started
    assert checklists.get(conn, family["id"]) is None                    # and no checklist she didn't ask for


def test_an_old_doctor_we_cannot_find_is_said_plainly(conn, family):  # noqa: F811
    ex = Extraction(intent="other", facts=[QuotedFact(key="prior_provider", value="Dr Nobody Clinic",
                                                      quote="dr nobody clinic")])
    reply = turn(conn, family, "he used to go to dr nobody clinic", ex)
    assert "I couldn't find Dr Nobody Clinic in my directory" in reply
    assert "1. Find specialists near you\n2. Make a starter checklist" in reply


def test_yes_to_the_offer_starts_with_the_old_doctors_specialty(conn, moved):
    reply = turn(conn, moved, "yes please", Extraction(intent="approve"))
    assert reply.startswith(f"Starting with pediatric orthopedics, since that's what {PRIOR} was.\n\nTop picks:\n\n1. Mossgate")
    assert f"\n\nSame focus as {PRIOR}: 1, 2, 3.\n\n" in reply
    request = care_requests.open_request(conn, moved["id"])
    assert request["specialty"] == "pediatric orthopedics" and request["state"] == "shortlisted"
    top = care_requests.current_shortlist(conn, request["id"])[0]
    assert top["unknowns"]["like_prior"] == {"name": PRIOR, "shared": ["neuromuscular scoliosis"]}


def test_providers_back_in_spokane_are_never_offered(conn, moved):
    known = facts.current_facts(conn, moved["id"], moved["child_id"])
    for specialty in ("pediatric orthopedics", "pediatric neurology", "pediatric physical therapy"):
        ranked = rank(need_from_facts(known, specialty), providers_by_specialty(conn, specialty), TODAY, limit=50)
        assert ranked and not any("Spokane" in m.provider["address"] for m in ranked)


def test_checklist_is_built_on_request_with_a_source_on_every_line(conn, moved):
    assert client.get(f"/families/{moved['id']}/checklist").status_code == 404
    reply = turn(conn, moved, "checklist pls", Extraction(intent="make_checklist"))
    assert f"/checklist.html?f={moved['id']}" in reply and "5 things to line up" in reply
    conn.commit()

    data = client.get(f"/families/{moved['id']}/checklist").json()
    assert data["title"] == "Getting Sam's care set up after the move"
    titles = [t["title"] for t in data["todo"]]
    assert titles[0] == f"Find a pediatric orthopedics provider to take over from {PRIOR}"
    assert "Find a pediatric neurology provider" in titles and f"Ask {PRIOR} to send Sam's records" in titles
    assert data["todo"][0]["basis"] == "from what you told me"
    # Suggested from the diagnosis, and labelled as that rather than as something Dana said.
    neuro = next(t for t in data["todo"] if t["specialty"] == "pediatric neurology")
    assert neuro["basis"] == "common with this diagnosis, not something you told me"
    assert {t["status"] for t in data["todo"]} == {"todo"}
    assert {"label": "Previous doctor", "value": PRIOR, "quote": f"sam saw {PRIOR}"} in data["told"]
    assert all(f["source"] == "provider directory" for f in data["found"])
    assert any("list Fernleaf Health PPO" in f["text"] for f in data["found"])


def test_checklist_progress_follows_her_care_requests(conn, moved):
    turn(conn, moved, "checklist", Extraction(intent="make_checklist"))
    turn(conn, moved, "yes start looking", Extraction(intent="approve"), minutes=5)
    conn.commit()
    data = client.get(f"/families/{moved['id']}/checklist").json()
    ortho = data["todo"][0]
    assert ortho["status"] == "started" and ortho["request_id"]
    assert all(t["status"] == "todo" for t in data["todo"][1:])


def test_old_doctor_is_named_only_in_a_request_to_the_same_kind_of_specialist(conn, moved):
    turn(conn, moved, "yes", Extraction(intent="approve"))
    turn(conn, moved, "first one", Extraction(intent="pick", pick_option=1, pick_quote="first one"), minutes=1)
    body = drafts.latest_draft(conn, care_requests.open_request(conn, moved["id"])["id"])["body"]
    assert f"Previously seen by: {PRIOR} (Spokane)" in body

    built = checklist.build(conn, moved["id"], moved["child_id"])
    assert built["todo"][1]["say"] == "find a pediatric neurology provider for Sam"
    from app.care.drafts import request_draft
    rows = facts.current_fact_rows(conn, moved["id"], moved["child_id"])
    assert "Previously seen by" not in request_draft("Dana", "Sam", "pediatric neurology", rows,
                                                     prior_specialty="pediatric orthopedics")["body"]
