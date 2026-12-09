"""Data access for the ``notifications`` table."""
from .db import fetch_all, scalar


def insert(conn, user_id, message, ntype, sent_at=None):
    if sent_at is None:
        cur = conn.execute(
            "INSERT INTO notifications (user_id, message, type) VALUES (?, ?, ?)",
            (user_id, message, ntype),
        )
    else:
        cur = conn.execute(
            "INSERT INTO notifications (user_id, message, type, sent_at) VALUES (?, ?, ?, ?)",
            (user_id, message, ntype, sent_at),
        )
    return cur.lastrowid


def list_for_user(conn, user_id, limit=20):
    return fetch_all(
        conn,
        """SELECT * FROM notifications WHERE user_id = ?
           ORDER BY sent_at DESC, notification_id DESC LIMIT ?""",
        (user_id, limit),
    )


def unread_count(conn, user_id):
    return scalar(
        conn,
        "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
        (user_id,),
    )


def exists_unread(conn, user_id, ntype, message):
    return bool(
        scalar(
            conn,
            """SELECT COUNT(*) FROM notifications
               WHERE user_id = ? AND type = ? AND message = ? AND is_read = 0""",
            (user_id, ntype, message),
        )
    )


def mark_read(conn, user_id, notification_id):
    conn.execute(
        "UPDATE notifications SET is_read = 1 WHERE notification_id = ? AND user_id = ?",
        (notification_id, user_id),
    )


def mark_all_read(conn, user_id):
    conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user_id,))
