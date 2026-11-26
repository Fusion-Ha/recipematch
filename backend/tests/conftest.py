import os
import uuid

import psycopg
import pytest

from recipematch.config import load_settings
from recipematch.ingest import SCHEMA_PATH


@pytest.fixture
def db():
    """A database connection whose tables live in a new, empty schema that is dropped afterwards,
    so tests never touch the loaded recipes. Skipped locally when the database is not running;
    in CI (where CI is set) a missing database is an error."""
    try:
        conn = psycopg.connect(load_settings().database_url, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"database not running: {error}")
    schema = f"test_{uuid.uuid4().hex[:12]}"
    try:
        conn.execute(f"CREATE SCHEMA {schema}")
        conn.execute(f"SET search_path TO {schema}")
        conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        yield conn
    finally:
        conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        conn.close()
