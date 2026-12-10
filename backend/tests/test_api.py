"""Thread routes."""
import uuid

from fastapi.testclient import TestClient

from app.main import app
from test_pipeline import family  # noqa: F401  (fixture)

client = TestClient(app)          # not used as a context manager, so the turn worker stays off


def test_sending_a_text_stores_it_and_the_thread_shows_it(family):  # noqa: F811
    r = client.post("/messages", json={"family_id": str(family["id"]), "body": "  need a scoliosis doc  "})
    assert r.status_code == 202
    thread = client.get("/messages", params={"family_id": str(family["id"])}).json()
    assert thread[-1]["body"] == "need a scoliosis doc"
    assert thread[-1]["direction"] == "in" and thread[-1]["turn_id"] is None


def test_unknown_family_and_empty_text_are_rejected(database):
    assert client.post("/messages", json={"family_id": str(uuid.uuid4()), "body": "hi"}).status_code == 404
    assert client.post("/messages", json={"family_id": str(uuid.uuid4()), "body": ""}).status_code == 422


def test_demo_reset_wipes_the_thread_back_to_sign_up(database):
    import seed
    family = str(seed.FAMILY["id"])
    assert client.post("/messages", json={"family_id": family, "body": "hello"}).status_code == 202
    assert client.post("/demo/reset").json() == {"reset": True}
    thread = client.get("/messages", params={"family_id": family}).json()
    assert [m["direction"] for m in thread] == ["in", "in", "out"]         # just the sign-up texts and the welcome
    assert thread[-1]["body"] == seed.WELCOME
