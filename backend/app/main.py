"""FastAPI entry point. Routes live in app.api; this file only wires them up and starts the workers."""
import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import care, messages
from app.followups import worker as followup_worker
from app.pipeline import worker

log = logging.getLogger(__name__)
_extractor = None


def _tick() -> None:
    global _extractor
    if _extractor is None:
        from app.pipeline.extract import ClaudeExtractor
        _extractor = ClaudeExtractor()      # without credentials each turn fails and gets the apology reply
    worker.tick(_extractor)
    followup_worker.tick()


async def _run_worker() -> None:
    while True:
        try:
            await asyncio.to_thread(_tick)
        except Exception:
            log.exception("turn worker tick failed")
        await asyncio.sleep(0.5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_run_worker())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Florence Care Finder", lifespan=lifespan)
app.include_router(messages.router)
app.include_router(care.router)


@app.get("/health")
def health() -> dict:
    return {"ok": True}
