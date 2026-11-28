"""Shared fixtures for api tests.

Tests that need the DB (marked `db`) run inside a transaction with force_rollback,
so they leave no data in the real Postgres.
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from app.config import get_settings


@pytest.fixture
def anyio_backend() -> str:
    """Select the backend for the pytest anyio plugin."""
    return "asyncio"


class Borrowed:
    """Context manager that returns the shared connection without committing or closing it."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def __enter__(self) -> psycopg.Connection:
        return self._conn

    def __exit__(self, *exc_info: Any) -> None:
        return None


@pytest.fixture
def db_conn() -> Iterator[psycopg.Connection]:
    """A real Postgres connection; all changes are rolled back when the test ends."""
    conn = psycopg.connect(**get_settings().postgres_conninfo(), row_factory=dict_row)
    try:
        with conn.transaction(force_rollback=True):
            yield conn
    finally:
        conn.close()
