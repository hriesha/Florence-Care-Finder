"""Replay scenario files against the app with the real model and print pass/fail per scenario.

Each scenario is a short conversation plus what must be true afterwards. Texts go in through
the API; the turn worker is then run directly so nothing waits on the burst timer. Every
scenario gets its own family in a throwaway database (florence_eval), so runs don't touch
the dev thread and can go in parallel. Uses real Claude calls: about a cent per turn.

    make eval                    run everything
    make eval ARGS="--only yes"  run scenarios whose file name contains "yes"
    make eval ARGS="--list"      list scenarios and what each is for
"""
import argparse
import contextlib
import io
import json
import os
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = Path(__file__).resolve().parent / "scenarios"
sys.path.insert(0, str(ROOT / "scripts"))
load_dotenv(ROOT / ".env")
_BASE = os.environ.get("DATABASE_URL", "postgresql://florence:florence@localhost:5432/florence")
os.environ["DATABASE_URL"] = _BASE.rsplit("/", 1)[0] + "/florence_eval"   # before any app import

from fastapi.testclient import TestClient  # noqa: E402

import seed  # noqa: E402
from app.followups import worker as followup_worker  # noqa: E402
from app.main import app  # noqa: E402
from app.pipeline import worker  # noqa: E402
from app.pipeline.extract import ClaudeExtractor  # noqa: E402
from app.store import care_requests, checklists, facts, followups, messages, migrate, seeding  # noqa: E402
from app.store.db import connect  # noqa: E402

PRICE_IN, PRICE_OUT = 4 / 1_000_000, 20 / 1_000_000      # claude-opus-5-5, dollars per token


class Meter:
    """Counts model calls and tokens so the run can print what it cost."""

    def __init__(self, extractor: ClaudeExtractor) -> None:
        self.calls = self.tokens_in = self.tokens_out = 0
        self._lock = threading.Lock()
        original = extractor.client.beta.messages.parse

        def counted(**kwargs):
            response = original(**kwargs)
            with self._lock:
                self.calls += 1
                self.tokens_in += response.usage.input_tokens
                self.tokens_out += response.usage.output_tokens
            return response

        extractor.client.beta.messages.parse = counted

    def cost(self) -> float:
        return self.tokens_in * PRICE_IN + self.tokens_out * PRICE_OUT


def fresh_database() -> None:
    with psycopg.connect(_BASE, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS florence_eval WITH (FORCE)")
        admin.execute("CREATE DATABASE florence_eval")
    with contextlib.redirect_stdout(io.StringIO()):      # the migrate and seed chatter isn't a result
        migrate.main()
        seed.main()


def new_family(profile: str) -> dict:
    """profile 'dana': everything Dana told Florence at sign-up. 'blank': a parent Florence knows nothing about."""
    fid, cid = uuid.uuid4(), uuid.uuid4()
    with connect() as conn:
        seeding.upsert_family(conn, {"id": fid, "parent_name": "Dana", "tz": "America/Los_Angeles",
                                     "phone": f"+1206555{uuid.uuid4().int % 10**8:08d}"})
        seeding.upsert_child(conn, {"id": cid, "family_id": fid, "first_name": "Sam"})
        if profile == "dana":
            turn_id = uuid.uuid4()
            sent = datetime.now(timezone.utc) - timedelta(days=1)
            ids = {name: messages.add_message(conn, fid, "in", m["body"], turn_id=turn_id, received_at=sent)
                   for name, m in seed.MESSAGES.items() if m["direction"] == "in"}
            messages.add_message(conn, fid, "out", seed.WELCOME, turn_id=turn_id, received_at=sent)
            for key, value, source, quote, about_sam in seed.FACTS:
                facts.set_fact(conn, fid, cid if about_sam else None, key, value, ids[source], quote)
    return {"id": fid, "child_id": cid}


class Run:
    """One scenario against one family."""

    def __init__(self, scenario: dict, extractor) -> None:
        self.scenario = scenario
        self.extractor = extractor
        self.family = new_family(scenario.get("profile", "dana"))
        self.api = TestClient(app)
        self.failures: list[str] = []
        self.replies: list[str] = []          # Florence's texts from the latest step
        self.log: list[str] = []

    # Steps ---------------------------------------------------------------
    def _outs(self) -> list[str]:
        thread = self.api.get("/messages", params={"family_id": str(self.family["id"])}).json()
        return [m["body"] for m in thread if m["direction"] == "out"]

    def _after(self, before: int) -> None:
        self.replies = self._outs()[before:]
        for reply in self.replies:
            self.log.append("  FLORENCE: " + reply.replace("\n", "\n            "))

    def say(self, texts) -> None:
        before = len(self._outs())
        for text in [texts] if isinstance(texts, str) else texts:
            r = self.api.post("/messages", json={"family_id": str(self.family["id"]), "body": text})
            assert r.status_code == 202, r.text
            self.log.append(f"  DANA: {text}")
        worker.tick(self.extractor, now=datetime.now(timezone.utc) + timedelta(seconds=30), quiet=4,
                    only_family=self.family["id"])
        self._after(before)

    def office(self, reply: dict) -> None:
        before = len(self._outs())
        r = self.api.post(f"/care-requests/{self._request()['id']}/office-reply", json=reply)
        self.log.append(f"  OFFICE: {reply['body']} ({r.status_code})")
        self._after(before)

    def clock(self, to: str) -> None:
        """Run the follow-up worker as if it were: 'check_in' (when it's due), 'check_in_at_night'
        (due, but 11pm her time), or 'weeks_later'."""
        before = len(self._outs())
        with connect() as conn:
            rows = followups.for_request(conn, self._request()["id"])
        due = next((f["due_at"] for f in rows if f["kind"] == "nudge_parent"), datetime.now(timezone.utc))
        if to == "check_in":
            at = due
        elif to == "check_in_at_night":
            local = due.astimezone(ZoneInfo("America/Los_Angeles")).replace(hour=23, minute=0)
            at = local.astimezone(timezone.utc)
        else:
            at = due + timedelta(days=30)
        results = followup_worker.tick(at, self._request()["id"])
        self.log.append(f"  CLOCK: {to} -> {results}")
        self._after(before)

    # Checks ---------------------------------------------------------------
    def _request(self) -> dict | None:
        with connect() as conn:
            return care_requests.latest_request(conn, self.family["id"])

    def check(self, expect: dict) -> None:
        text = "\n".join(self.replies)
        low = text.lower()
        request = self._request()
        detail = self.api.get(f"/care-requests/{request['id']}").json() if request else None
        prefs = (detail["request"]["preferences"] if detail else None) or {}
        with connect() as conn:
            known = facts.current_facts(conn, self.family["id"], self.family["child_id"])
            has_checklist = checklists.get(conn, self.family["id"]) is not None

        def fail(message: str) -> None:
            self.failures.append(message)
            self.log.append(f"  FAIL: {message}")

        for name, want in expect.items():
            if name == "replies" and len(self.replies) != want:
                fail(f"expected {want} replies, got {len(self.replies)}")
            elif name == "reply_has":
                for piece in want:
                    if piece.lower() not in low:
                        fail(f"reply should contain {piece!r}")
            elif name == "reply_has_any" and not any(piece.lower() in low for piece in want):
                fail(f"reply should contain one of {want}")
            elif name == "reply_lacks":
                for piece in want:
                    if piece.lower() in low:
                        fail(f"reply should not contain {piece!r}")
            elif name == "state" and (request["state"] if request else None) != want:
                fail(f"state should be {want}, is {request['state'] if request else None}")
            elif name == "specialty" and (request["specialty"] if request else None) != want:
                fail(f"specialty should be {want}, is {request['specialty'] if request else None}")
            elif name in ("must", "more", "ignore") and sorted(prefs.get(name) or []) != sorted(want):
                fail(f"{name} should be {want}, is {prefs.get(name) or []}")
            elif name == "max_wait_days" and prefs.get("max_wait_days") != want:
                fail(f"max_wait_days should be {want}, is {prefs.get('max_wait_days')}")
            elif name == "top_pick" and (not detail or not detail["shortlist"]
                                         or want not in detail["shortlist"][0]["name"]):
                fail(f"top pick should be {want}")
            elif name == "outbox" and len(detail["outbox"] if detail else []) != want:
                fail(f"outbox should hold {want}, holds {len(detail['outbox'] if detail else [])}")
            elif name == "draft_version" and (detail["draft"] or {}).get("version") != want:
                fail(f"draft version should be {want}, is {(detail['draft'] or {}).get('version')}")
            elif name in ("draft_has", "draft_lacks"):
                body = ((detail or {}).get("draft") or {}).get("body", "").lower()
                for piece in want:
                    if (piece.lower() in body) != (name == "draft_has"):
                        fail(f"draft should {'contain' if name == 'draft_has' else 'not contain'} {piece!r}")
            elif name == "facts":
                for key, value in want.items():
                    if known.get(key) != value:
                        fail(f"fact {key} should be {value!r}, is {known.get(key)!r}")
            elif name == "no_facts":
                for key in want:
                    if key in known:
                        fail(f"fact {key} should not be on file, is {known[key]!r}")
            elif name == "checklist" and has_checklist != want:
                fail(f"checklist exists should be {want}")
            elif name == "follow_ups":
                got = {f["kind"]: f["status"] for f in (detail["followups"] if detail else [])}
                if got != want:
                    fail(f"follow-ups should be {want}, are {got}")

    def run(self) -> "Run":
        try:
            for step in self.scenario["steps"]:
                if "say" in step:
                    self.say(step["say"])
                elif "office" in step:
                    self.office(step["office"])
                elif "clock" in step:
                    self.clock(step["clock"])
                if "expect" in step:
                    self.check(step["expect"])
        except Exception as error:                       # a crash is a failed scenario, not a failed run
            self.failures.append(f"crashed: {type(error).__name__}: {error}")
        return self


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="run scenarios whose file name contains this")
    parser.add_argument("--list", action="store_true", help="list scenarios and exit")
    parser.add_argument("--verbose", action="store_true", help="print every conversation, not just failures")
    args = parser.parse_args()

    files = sorted(f for f in SCENARIOS.glob("*.json") if not args.only or args.only in f.name)
    scenarios = [(f.stem, json.loads(f.read_text())) for f in files]
    if args.list:
        for name, scenario in scenarios:
            print(f"{name:<34} {scenario['checks']}")
        return 0
    if not scenarios:
        print("no scenarios matched")
        return 1

    fresh_database()
    extractor = ClaudeExtractor()
    meter = Meter(extractor)
    with ThreadPoolExecutor(6) as pool:
        runs = list(pool.map(lambda item: Run(item[1], extractor).run(), scenarios))

    passed = 0
    for (name, scenario), run in zip(scenarios, runs):
        ok = not run.failures
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:<34} {scenario['checks']}")
        if args.verbose or not ok:
            print("\n".join(run.log))
            for failure in run.failures:
                if failure.startswith("crashed"):
                    print(f"  FAIL: {failure}")
    print(f"\n{passed} of {len(runs)} scenarios passed. "
          f"{meter.calls} model calls, {meter.tokens_in:,} tokens in, {meter.tokens_out:,} out, about ${meter.cost():.2f}.")
    return 0 if passed == len(runs) else 1


if __name__ == "__main__":
    sys.exit(main())
