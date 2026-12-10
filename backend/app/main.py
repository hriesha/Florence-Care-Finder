"""FastAPI entry point. Routes live in app.api; this file only wires them up and starts the workers."""
import asyncio
import contextlib
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import care, messages
from app.followups import worker as followup_worker
from app.pipeline import worker

log = logging.getLogger(__name__)
_extractor = None


def _tick() -> None:
    global _extractor
    if _extractor is None:
        if os.environ.get("ANTHROPIC_API_KEY", "").strip():
            from app.pipeline.extract import ClaudeExtractor
            _extractor = ClaudeExtractor()
        else:
            _extractor = _no_key                # every turn gets a plain "the key isn't set" reply
    worker.tick(_extractor)
    followup_worker.tick()


def _no_key(text, context):
    raise worker.MissingKey()


async def _run_worker() -> None:
    while True:
        try:
            await asyncio.to_thread(_tick)
        except Exception:
            log.exception("turn worker tick failed")
        await asyncio.sleep(0.5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        print("\n*** ANTHROPIC_API_KEY is not set. The pages will load, but Florence can't read texts. ***\n"
              "*** Start again with:  ANTHROPIC_API_KEY=sk-ant-... docker compose up              ***\n", flush=True)
        worker.setup_problem = "ANTHROPIC_API_KEY isn't set"
    task = asyncio.create_task(_run_worker())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Florence Care Finder", lifespan=lifespan)
app.add_middleware(                           # the web pages are served from :5173
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(messages.router)
app.include_router(care.router)


@app.get("/health")
def health() -> dict:
    return {"ok": True, "setup_problem": worker.setup_problem}
