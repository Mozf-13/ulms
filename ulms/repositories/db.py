"""SQLite connection helpers and UTC timestamp utilities.

* Every connection runs with ``PRAGMA foreign_keys = ON``.
* ``transaction()`` opens ``BEGIN IMMEDIATE`` and commits on success or rolls
  back on any exception, so a service call is all-or-nothing (including the
  rows inserted by the ``trg_after_loan_return`` trigger).
* All timestamps are stored as naive UTC strings ``YYYY-MM-DD HH:MM:SS`` -- the
  same format as SQLite's ``CURRENT_TIMESTAMP`` -- so string comparison and
  ``julianday()`` both work.
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("ULMS_DB", os.path.join(BASE_DIR, "ulms.db"))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")
DB_FORMAT = "%Y-%m-%d %H:%M:%S"


# ---------------------------------------------------------------- time utils
def utc_now():
    """Current UTC time as a naive datetime truncated to whole seconds."""
    return datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)


def to_db(moment):
    return moment.strftime(DB_FORMAT)


def from_db(text):
    return datetime.strptime(text, DB_FORMAT)


def now_str():
    return to_db(utc_now())


# --------------------------------------------------------------- connections
def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def connection():
    """Read-only style helper: opens a connection and always closes it."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction():
    """Run a block atomically. Commits on success, rolls back on any error."""
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


# ------------------------------------------------------------- query helpers
def fetch_all(conn, sql, params=()):
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def fetch_one(conn, sql, params=()):
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row else None


def scalar(conn, sql, params=()):
    row = conn.execute(sql, params).fetchone()
    return row[0] if row else None
