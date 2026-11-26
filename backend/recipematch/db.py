"""Database connection for RecipeMatch."""

from __future__ import annotations

import psycopg

from recipematch.config import load_settings


def connect() -> psycopg.Connection:
    """Open a connection to the database given by DATABASE_URL."""
    return psycopg.connect(load_settings().database_url)
