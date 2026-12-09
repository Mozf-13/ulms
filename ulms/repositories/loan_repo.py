"""Data access for the ``loans`` table."""
from .db import fetch_all, fetch_one, scalar

_LOAN_DETAIL = """
    SELECT l.loan_id, l.user_id, l.copy_id, l.borrow_date, l.due_date, l.return_date,
           l.renewal_count, l.status,
           bc.barcode, bc.isbn, b.title, b.author, b.replacement_cost,
           u.full_name AS borrower_name, u.university_code AS borrower_code,
           u.role AS borrower_role,
           f.amount AS fine_amount, f.status AS fine_status
    FROM loans l
    JOIN book_copies bc ON bc.copy_id = l.copy_id
    JOIN books b ON b.isbn = bc.isbn
    JOIN users u ON u.user_id = l.user_id
    LEFT JOIN fines f ON f.loan_id = l.loan_id
"""


def insert(conn, user_id, copy_id, borrow_date, due_date, status="ACTIVE"):
    cur = conn.execute(
        """INSERT INTO loans (user_id, copy_id, borrow_date, due_date, status)
           VALUES (?, ?, ?, ?, ?)""",
        (user_id, copy_id, borrow_date, due_date, status),
    )
    return cur.lastrowid


def get(conn, loan_id):
    return fetch_one(conn, _LOAN_DETAIL + " WHERE l.loan_id = ?", (loan_id,))


def get_active_by_copy(conn, copy_id):
    return fetch_one(
        conn,
        _LOAN_DETAIL + " WHERE l.copy_id = ? AND l.return_date IS NULL",
        (copy_id,),
    )


def list_active_for_user(conn, user_id):
    return fetch_all(
        conn,
        _LOAN_DETAIL + " WHERE l.user_id = ? AND l.return_date IS NULL ORDER BY l.due_date",
        (user_id,),
    )


def list_history_for_user(conn, user_id, limit=15):
    return fetch_all(
        conn,
        _LOAN_DETAIL
        + " WHERE l.user_id = ? AND l.return_date IS NOT NULL"
        + " ORDER BY l.return_date DESC LIMIT ?",
        (user_id, limit),
    )


def list_all_active(conn):
    return fetch_all(
        conn, _LOAN_DETAIL + " WHERE l.return_date IS NULL ORDER BY l.due_date"
    )


def list_overdue(conn, now):
    return fetch_all(
        conn,
        _LOAN_DETAIL + " WHERE l.return_date IS NULL AND l.due_date < ? ORDER BY l.due_date",
        (now,),
    )


def count_active(conn, user_id):
    return scalar(
        conn,
        "SELECT COUNT(*) FROM loans WHERE user_id = ? AND return_date IS NULL",
        (user_id,),
    )


def count_overdue(conn, user_id, now):
    return scalar(
        conn,
        """SELECT COUNT(*) FROM loans
           WHERE user_id = ? AND return_date IS NULL AND due_date < ?""",
        (user_id, now),
    )


def mark_returned(conn, loan_id, return_date):
    """Setting return_date fires trg_after_loan_return (BR-06) when the loan is late."""
    conn.execute(
        "UPDATE loans SET return_date = ?, status = 'RETURNED' WHERE loan_id = ?",
        (return_date, loan_id),
    )


def extend_due_date(conn, loan_id, new_due_date):
    conn.execute(
        """UPDATE loans SET due_date = ?, renewal_count = renewal_count + 1
           WHERE loan_id = ?""",
        (new_due_date, loan_id),
    )


def sync_overdue_status(conn, now):
    """Flag unreturned, past-due loans as OVERDUE (display convenience only)."""
    conn.execute(
        """UPDATE loans SET status = 'OVERDUE'
           WHERE return_date IS NULL AND status = 'ACTIVE' AND due_date < ?""",
        (now,),
    )
