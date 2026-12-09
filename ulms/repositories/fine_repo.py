"""Data access for the ``fines`` table. Rows are created by trg_after_loan_return."""
from .db import fetch_all, fetch_one, scalar

_FINE_DETAIL = """
    SELECT f.*, l.user_id, l.due_date, l.return_date,
           u.full_name AS user_name, u.university_code AS user_code,
           b.title
    FROM fines f
    JOIN loans l ON l.loan_id = f.loan_id
    JOIN users u ON u.user_id = l.user_id
    JOIN book_copies bc ON bc.copy_id = l.copy_id
    JOIN books b ON b.isbn = bc.isbn
"""


def get(conn, fine_id):
    return fetch_one(conn, _FINE_DETAIL + " WHERE f.fine_id = ?", (fine_id,))


def get_by_loan(conn, loan_id):
    return fetch_one(conn, _FINE_DETAIL + " WHERE f.loan_id = ?", (loan_id,))


def unpaid_total(conn, user_id):
    return scalar(
        conn,
        """SELECT COALESCE(SUM(f.amount), 0)
           FROM fines f JOIN loans l ON l.loan_id = f.loan_id
           WHERE l.user_id = ? AND f.status = 'UNPAID'""",
        (user_id,),
    )


def list_for_user(conn, user_id):
    return fetch_all(
        conn,
        _FINE_DETAIL + " WHERE l.user_id = ? ORDER BY f.issued_date DESC",
        (user_id,),
    )


def list_unpaid(conn):
    return fetch_all(
        conn, _FINE_DETAIL + " WHERE f.status = 'UNPAID' ORDER BY f.issued_date"
    )


def mark_paid(conn, fine_id, paid_date):
    conn.execute(
        "UPDATE fines SET status = 'PAID', paid_date = ? WHERE fine_id = ?",
        (paid_date, fine_id),
    )
