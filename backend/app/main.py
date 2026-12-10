"""FastAPI entry point. Routes live in app.api; this file only wires them up."""
from fastapi import FastAPI

app = FastAPI(title="Florence Care Finder")


@app.get("/health")
def health() -> dict:
    return {"ok": True}
