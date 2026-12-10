"""Thread routes. Sending a text only stores it; the turn worker answers once she stops typing."""
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.store import families, messages
from app.store.db import connect

router = APIRouter()


class NewMessage(BaseModel):
    family_id: uuid.UUID
    body: str = Field(min_length=1, max_length=2000)


@router.post("/messages", status_code=202)
def send_message(msg: NewMessage) -> dict:
    with connect() as conn:
        if families.get_family(conn, msg.family_id) is None:
            raise HTTPException(404, "no such family")
        return {"id": messages.add_message(conn, msg.family_id, "in", msg.body.strip())}


@router.get("/messages")
def get_thread(family_id: uuid.UUID) -> list[dict]:
    with connect() as conn:
        return messages.thread(conn, family_id)
