"""Fines and the BR-02 borrowing-eligibility block.

Fine rows themselves are created by the SQLite trigger ``trg_after_loan_return``
(BR-06); this service only reads them, applies BR-02 and records payments.
"""
import math

from repositories import fine_repo, loan_repo
from repositories.db import connection, from_db, now_str, transaction, utc_now
from services import ServiceError

FINE_BLOCK_THRESHOLD = 35.00   # SAR -- blocked when unpaid fines are strictly above this
DAILY_FINE_RATE = 2.00         # SAR per started overdue day (mirrors the trigger)


def unpaid_total(conn, user_id):
    return round(float(fine_repo.unpaid_total(conn, user_id)), 2)


def blocking_reasons(conn, user_id):
    """BR-02: reasons why this user may not borrow, renew or reserve (empty = eligible)."""
    reasons = []
    total = unpaid_total(conn, user_id)
    if total > FINE_BLOCK_THRESHOLD:
        reasons.append(
            f"Unpaid fines of {total:.2f} SAR exceed the {FINE_BLOCK_THRESHOLD:.2f} SAR limit."
        )
    overdue = loan_repo.count_overdue(conn, user_id, now_str())
    if overdue:
        reasons.append(f"{overdue} overdue loan(s) must be returned first.")
    return reasons


def check_borrowing_eligibility(conn, user_id):
    """Raise ServiceError if BR-02 blocks the user."""
    reasons = blocking_reasons(conn, user_id)
    if reasons:
        raise ServiceError("Blocked (BR-02): " + " ".join(reasons))


def eligibility_status(user_id):
    with connection() as conn:
        reasons = blocking_reasons(conn, user_id)
        total = unpaid_total(conn, user_id)
    return {"blocked": bool(reasons), "reasons": reasons, "unpaid_total": total}


def estimate_fine(due_date, replacement_cost, as_of=None):
    """Projected fine for a still-unreturned loan (same maths as the trigger)."""
    as_of = as_of or utc_now()
    days_late = (as_of - from_db(due_date)).total_seconds() / 86400
    if days_late <= 0:
        return 0.0
    return min(math.ceil(days_late) * DAILY_FINE_RATE, float(replacement_cost))


def list_for_user(user_id):
    with connection() as conn:
        return fine_repo.list_for_user(conn, user_id)


def list_unpaid():
    with connection() as conn:
        return fine_repo.list_unpaid(conn)


def pay_fine(fine_id):
    """Librarian records a payment at the desk."""
    with transaction() as conn:
        fine = fine_repo.get(conn, fine_id)
        if not fine:
            raise ServiceError("Fine not found.")
        if fine["status"] == "PAID":
            raise ServiceError("This fine has already been paid.")
        fine_repo.mark_paid(conn, fine_id, now_str())
    return fine
