"""Tests run against their own database (florence_test), rebuilt each session, never the dev one."""
import os
import sys
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
load_dotenv(ROOT / ".env")

_BASE = os.environ.get("DATABASE_URL", "postgresql://florence:florence@localhost:5432/florence")
TEST_URL = _BASE.rsplit("/", 1)[0] + "/florence_test"
os.environ["DATABASE_URL"] = TEST_URL          # set before any app module opens a connection


@pytest.fixture(scope="session")
def database():
    """A freshly migrated and seeded test database. Skips the test if Postgres isn't running."""
    try:
        with psycopg.connect(_BASE, autocommit=True, connect_timeout=2) as admin:
            admin.execute("DROP DATABASE IF EXISTS florence_test WITH (FORCE)")
            admin.execute("CREATE DATABASE florence_test")
    except psycopg.OperationalError:
        pytest.skip("no database")
    from app.store import migrate
    import seed
    migrate.main()
    seed.main()
    return TEST_URL


@pytest.fixture
def conn(database):
    from app.store.db import connect
    with connect() as c:
        yield c
