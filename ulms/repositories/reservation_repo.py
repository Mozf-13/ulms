"""Data access for the ``reservations`` table (FIFO queue per ISBN)."""
from .db import fetch_all, fetch_one, scalar

# 1-based position among WAITING reservations for the same ISBN, ordered by
# created_at ASC (reservation_id breaks ties inside the same second).
_QUEUE_POSITION = """
    CASE WHEN r.status = 'WAITING' THEN (
        SELECT COUNT(*) FROM reservations q
        WHERE q.isbn = r.isbn AND q.status = 'WAITING'
          AND (q.created_at < r.created_at
               OR (q.created_at = r.created_at AND q.reservation_id <= r.reservation_id))
    ) END AS queue_position
"""

_DETAIL = f"""
    SELECT r.*, b.title, b.author, u.full_name AS user_name,
           u.university_code AS user_code, {_QUEUE_POSITION}
    FROM reservations r
    JOIN books b ON b.isbn = r.isbn
    JOIN users u ON u.user_id = r.user_id
"""


def insert(conn, user_id, isbn, created_at):
    cur = conn.execute(
        "INSERT INTO reservations (user_id, isbn, created_at, status) VALUES (?, ?, ?, 'WAITING')",
        (user_id, isbn, created_at),
    )
    return cur.lastrowid


def get(conn, reservation_id):
    return fetch_one(conn, _DETAIL + " WHERE r.reservation_id = ?", (reservation_id,))


def find_active_for_user_isbn(conn, user_id, isbn):
    return fetch_one(
        conn,
        _DETAIL + """ WHERE r.user_id = ? AND r.isbn = ?
                      AND r.status IN ('WAITING', 'READY_FOR_PICKUP')""",
        (user_id, isbn),
    )


def find_ready_for_user(conn, user_id, isbn):
    return fetch_one(
        conn,
        _DETAIL + " WHERE r.user_id = ? AND r.isbn = ? AND r.status = 'READY_FOR_PICKUP'",
        (user_id, isbn),
    )


def earliest_waiting(conn, isbn):
    return fetch_one(
        conn,
        _DETAIL + """ WHERE r.isbn = ? AND r.status = 'WAITING'
                      ORDER BY r.created_at ASC, r.reservation_id ASC LIMIT 1""",
        (isbn,),
    )


def has_waiting(conn, isbn):
    return bool(
        scalar(
            conn,
            "SELECT COUNT(*) FROM reservations WHERE isbn = ? AND status = 'WAITING'",
            (isbn,),
        )
    )


def list_active_for_user(conn, user_id):
    return fetch_all(
        conn,
        _DETAIL + """ WHERE r.user_id = ? AND r.status IN ('WAITING', 'READY_FOR_PICKUP')
                      ORDER BY r.created_at ASC, r.reservation_id ASC""",
        (user_id,),
    )


def list_active(conn):
    return fetch_all(
        conn,
        _DETAIL + """ WHERE r.status IN ('WAITING', 'READY_FOR_PICKUP')
                      ORDER BY b.title, r.created_at ASC, r.reservation_id ASC""",
    )


def list_expired_ready(conn, now):
    return fetch_all(
        conn,
        _DETAIL + """ WHERE r.status = 'READY_FOR_PICKUP'
                      AND r.expires_at IS NOT NULL AND r.expires_at < ?
                      ORDER BY r.expires_at""",
        (now,),
    )


def set_ready(conn, reservation_id, expires_at):
    conn.execute(
        "UPDATE reservations SET status = 'READY_FOR_PICKUP', expires_at = ? WHERE reservation_id = ?",
        (expires_at, reservation_id),
    )


def set_status(conn, reservation_id, status):
    conn.execute(
        "UPDATE reservations SET status = ? WHERE reservation_id = ?",
        (status, reservation_id),
    )
