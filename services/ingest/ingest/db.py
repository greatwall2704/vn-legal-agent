"""Postgres connection for read/write code (plain psycopg).

The connection runs in autocommit mode; every write is wrapped in `with conn.transaction():`.
Alembic uses its own SQLAlchemy engine (see migrations/env.py).
"""
from __future__ import annotations

import psycopg

from ingest.config import Settings


def connect(settings: Settings) -> psycopg.Connection:
    """Open a new connection to the project's Postgres."""
    return psycopg.connect(**settings.postgres_conninfo(), autocommit=True)
