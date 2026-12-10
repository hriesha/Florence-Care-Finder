"""Wipe the database and seed it again. Use before a demo to get back to a fresh thread."""
import seed
from app.store import seeding
from app.store.db import connect

if __name__ == "__main__":
    with connect() as conn:
        seeding.wipe(conn)
    seed.main()
