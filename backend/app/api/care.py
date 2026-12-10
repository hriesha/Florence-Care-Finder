"""Care request routes: what the linked pages show, and a way to play the office's reply."""
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.care import checklist, service
from app.followups import worker as followup_worker
from app.store import care_requests, checklists, drafts, families, followups, providers
from app.store.db import connect

router = APIRouter()


@router.get("/families")
def list_families() -> list[dict]:
    with connect() as conn:
        return families.list_families(conn)


@router.get("/families/{family_id}/care-request")
def latest_care_request(family_id: uuid.UUID) -> dict | None:
    with connect() as conn:
        return care_requests.latest_request(conn, family_id)


@router.get("/families/{family_id}/checklist")
def get_checklist(family_id: uuid.UUID) -> dict:
    with connect() as conn:
        row = checklists.get(conn, family_id)
        if row is None:
            raise HTTPException(404, "no checklist yet")
        return {**checklist.with_progress(conn, family_id, row["content"]), "updated_at": row["updated_at"]}


@router.get("/care-requests/{request_id}")
def get_care_request(request_id: uuid.UUID) -> dict:
    """Everything the shortlist and draft pages need for one request."""
    with connect() as conn:
        request = care_requests.get_request(conn, request_id)
        if request is None:
            raise HTTPException(404, "no such care request")
        chosen = request["chosen_provider"]
        return {
            "request": request,
            "shortlist": care_requests.current_shortlist(conn, request_id),
            "provider": providers.get_provider(conn, chosen) if chosen else None,
            "draft": drafts.latest_draft(conn, request_id),
            "outbox": drafts.outbox(conn, request_id),
            "followups": followups.for_request(conn, request_id),
            "events": care_requests.events(conn, request_id),
        }


class OfficeReply(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    outcome: Literal["booked", "declined"] | None = None


@router.post("/care-requests/{request_id}/office-reply")
def office_reply(request_id: uuid.UUID, reply: OfficeReply) -> dict:
    """Simulated: there's no real inbox, so this stands in for the office answering."""
    with connect() as conn:
        told = service.office_replied(conn, request_id, reply.body, reply.outcome)
        if told is None:
            raise HTTPException(409, "this request isn't waiting on a reply")
        return {"told_dana": told}


@router.post("/demo/reset")
def demo_reset() -> dict:
    """Demo only: wipe everything and seed again, back to a thread with just the sign-up texts."""
    import importlib.util
    from pathlib import Path

    from app.store import seeding
    path = Path(__file__).resolve().parents[3] / "scripts" / "seed.py"
    spec = importlib.util.spec_from_file_location("seed", path)
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    with connect() as conn:
        seeding.wipe(conn)
    seed.main()
    return {"reset": True}


@router.post("/care-requests/{request_id}/skip-to-check-in")
def skip_to_check_in(request_id: uuid.UUID) -> dict:
    """Demo only: run the follow-up worker as if the clock had reached this request's check-in."""
    with connect() as conn:
        pending = [f for f in followups.for_request(conn, request_id) if f["status"] == "pending"]
    if not pending:
        raise HTTPException(409, "no check-in is scheduled for this request")
    return {"ran_at": pending[0]["due_at"], "results": followup_worker.tick(pending[0]["due_at"], request_id)}
