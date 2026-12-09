"""Loans: borrow/checkout, return, renew (BR-01, BR-02, BR-04, BR-05).

Loan quotas and durations are looked up through the Strategy pattern: each
borrower category has its own ``LoanPolicy`` and the service never branches on
the role name itself.
"""
from abc import ABC, abstractmethod
from datetime import timedelta

from repositories import book_repo, fine_repo, loan_repo, reservation_repo, user_repo
from repositories.db import (
    connection, from_db, now_str, to_db, transaction, utc_now,
)
from services import ServiceError, fine_service, reservation_service


# ------------------------------------------------------ BR-01 loan strategies
class LoanPolicy(ABC):
    role = ""

    @property
    @abstractmethod
    def max_active_loans(self):
        ...

    @property
    @abstractmethod
    def loan_days(self):
        ...

    def due_date_from(self, start):
        return start + timedelta(days=self.loan_days)

    def describe(self):
        return f"up to {self.max_active_loans} active loans, {self.loan_days} days each"


class StudentLoanPolicy(LoanPolicy):
    role = "STUDENT"
    max_active_loans = 3
    loan_days = 14


class FacultyLoanPolicy(LoanPolicy):
    role = "FACULTY"
    max_active_loans = 6
    loan_days = 30


_POLICIES = {policy.role: policy for policy in (StudentLoanPolicy(), FacultyLoanPolicy())}


def get_policy(role):
    try:
        return _POLICIES[role]
    except KeyError:
        raise ServiceError("Only students and faculty members can borrow books.") from None


# ------------------------------------------------------------------ internals
def _annotate(loan, now):
    loan["is_overdue"] = loan["return_date"] is None and loan["due_date"] < now
    loan["projected_fine"] = (
        fine_service.estimate_fine(loan["due_date"], loan["replacement_cost"])
        if loan["is_overdue"] else 0.0
    )
    loan["can_renew"] = loan["renewal_count"] < 1 and not loan["is_overdue"]
    return loan


def _prepare(conn):
    """Housekeeping that every write operation starts with."""
    reservation_service.expire_stale(conn)
    loan_repo.sync_overdue_status(conn, now_str())


def _checkout(conn, user, copy):
    """Create a loan for ``user`` on ``copy`` after enforcing BR-01, BR-02, BR-04."""
    policy = get_policy(user["role"])
    user_id, copy_id, isbn = user["user_id"], copy["copy_id"], copy["isbn"]

    fine_service.check_borrowing_eligibility(conn, user_id)                    # BR-02
    if loan_repo.count_active(conn, user_id) >= policy.max_active_loans:       # BR-01
        raise ServiceError(
            f"Loan limit reached (BR-01): a {user['role'].title()} account may hold "
            f"{policy.max_active_loans} active loans at a time."
        )

    ready = reservation_repo.find_ready_for_user(conn, user_id, isbn)
    if copy["status"] == "RESERVED":
        if not ready:
            raise ServiceError("This copy is on hold for another borrower's reservation.")
    elif copy["status"] != "AVAILABLE":
        raise ServiceError(f"This copy cannot be lent right now (status: {copy['status']}).")

    now = utc_now()
    due = policy.due_date_from(now)
    loan_id = loan_repo.insert(conn, user_id, copy_id, to_db(now), to_db(due))
    book_repo.set_copy_status(conn, copy_id, "BORROWED")

    if ready:                                                                  # BR-04 pickup
        reservation_service.fulfill(conn, ready["reservation_id"])
        if copy["status"] == "AVAILABLE":
            # The borrower took a different copy than the one held for them:
            # release the held copy to the next person in the queue (or the shelf).
            held = book_repo.find_reserved_copy(conn, isbn)
            if held:
                reservation_service.dispatch_returned_copy(conn, held["copy_id"], isbn)

    book = book_repo.get_book(conn, isbn)
    return {
        "loan_id": loan_id,
        "title": book["title"],
        "due_date": to_db(due),
        "borrower_name": user["full_name"],
        "from_reservation": bool(ready),
    }


# ------------------------------------------------------------ public workflows
def borrow_book(user_id, isbn):
    """Self-service borrow of a title; picks the reserved copy if one is held for the user."""
    with transaction() as conn:
        _prepare(conn)
        user = user_repo.get_by_id(conn, user_id)
        if not user:
            raise ServiceError("User not found.")
        if not book_repo.get_book(conn, isbn):
            raise ServiceError("Book not found.")
        get_policy(user["role"])

        ready = reservation_repo.find_ready_for_user(conn, user_id, isbn)
        copy = (book_repo.find_reserved_copy(conn, isbn) if ready
                else book_repo.find_available_copy(conn, isbn))
        if copy is None:
            raise ServiceError("No copy is available right now. You can reserve this title instead.")
        return _checkout(conn, user, copy)


def checkout_by_barcode(university_code, barcode):
    """Librarian desk checkout: borrower's university code + the copy's barcode."""
    with transaction() as conn:
        _prepare(conn)
        user = user_repo.get_by_university_code(conn, (university_code or "").strip())
        if not user:
            raise ServiceError("No borrower found with that university code.")
        copy = book_repo.get_copy_by_barcode(conn, (barcode or "").strip())
        if not copy:
            raise ServiceError("No copy found with that barcode.")
        return _checkout(conn, user, copy)


def return_book(barcode):
    """BR-04 / BR-06: close the loan, let the trigger issue any fine, then dispatch the copy."""
    with transaction() as conn:
        _prepare(conn)
        copy = book_repo.get_copy_by_barcode(conn, (barcode or "").strip())
        if not copy:
            raise ServiceError("No copy found with that barcode.")
        loan = loan_repo.get_active_by_copy(conn, copy["copy_id"])
        if not loan:
            raise ServiceError("That copy is not currently on loan.")

        # Setting return_date fires trg_after_loan_return (BR-06) if the loan is late.
        loan_repo.mark_returned(conn, loan["loan_id"], now_str())
        fine = fine_repo.get_by_loan(conn, loan["loan_id"])

        reservation = reservation_service.dispatch_returned_copy(                # BR-04
            conn, copy["copy_id"], copy["isbn"]
        )
        return {
            "loan_id": loan["loan_id"],
            "title": loan["title"],
            "borrower_name": loan["borrower_name"],
            "fine_amount": fine["amount"] if fine else None,
            "reserved_for": reservation["user_name"] if reservation else None,
        }


returnBook = return_book  # alias matching the name used in the specification


def renew_loan(user_id, loan_id):
    """BR-05: renew once, never when overdue, blocked, or when someone is waiting."""
    with transaction() as conn:
        _prepare(conn)
        loan = loan_repo.get(conn, loan_id)
        if not loan or loan["user_id"] != user_id or loan["return_date"] is not None:
            raise ServiceError("Active loan not found.")
        user = user_repo.get_by_id(conn, user_id)
        policy = get_policy(user["role"])

        if loan["due_date"] < now_str():
            raise ServiceError("This loan is overdue and cannot be renewed. Please return the book.")
        fine_service.check_borrowing_eligibility(conn, user_id)                  # BR-02
        if loan["renewal_count"] >= 1:
            raise ServiceError("This loan has already been renewed once.")
        if reservation_repo.has_waiting(conn, loan["isbn"]):
            raise ServiceError("Another borrower is waiting for this title, so it cannot be renewed.")

        new_due = to_db(from_db(loan["due_date"]) + timedelta(days=policy.loan_days))
        loan_repo.extend_due_date(conn, loan_id, new_due)
    return {"title": loan["title"], "due_date": new_due}


# -------------------------------------------------------------- read helpers
def sync_overdue_status():
    with transaction() as conn:
        loan_repo.sync_overdue_status(conn, now_str())


def list_active_for_user(user_id):
    with connection() as conn:
        loans = loan_repo.list_active_for_user(conn, user_id)
    now = now_str()
    return [_annotate(loan, now) for loan in loans]


def list_history_for_user(user_id):
    with connection() as conn:
        return loan_repo.list_history_for_user(conn, user_id)


def list_active_loans():
    """Every unreturned loan, for the librarian desk."""
    with connection() as conn:
        loans = loan_repo.list_all_active(conn)
    now = now_str()
    return [_annotate(loan, now) for loan in loans]
