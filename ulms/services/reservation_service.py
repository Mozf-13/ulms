"""Reservations: FIFO queue (BR-03) and queue dispatch on return (BR-04).

The schema has no column linking a reservation to a physical copy, so the
invariant used throughout is:

    number of copies with status 'RESERVED' for an ISBN
        == number of 'READY_FOR_PICKUP' reservations for that ISBN

Copies of one title are interchangeable, so whichever RESERVED copy is found
first is handed over when a pickup happens or released when a hold lapses.
"""
from datetime import timedelta

from repositories import book_repo, reservation_repo, user_repo
from repositories.db import connection, now_str, to_db, transaction, utc_now
from services import ServiceError, fine_service, notification_service

PICKUP_WINDOW_HOURS = 48
BORROWER_ROLES = ("STUDENT", "FACULTY")


# ----------------------------------------------------------- internal helpers
def dispatch_returned_copy(conn, copy_id, isbn):
    """BR-04: decide what happens to a copy that just became free.

    * earliest WAITING reservation exists  -> READY_FOR_PICKUP (+48h), copy
      becomes RESERVED, and a RESERVATION_READY notification is inserted;
    * otherwise                            -> copy becomes AVAILABLE.

    Returns the reservation that received the copy, or None.
    """
    waiting = reservation_repo.earliest_waiting(conn, isbn)   # ORDER BY created_at ASC
    if waiting is None:
        book_repo.set_copy_status(conn, copy_id, "AVAILABLE")
        return None

    expires_at = to_db(utc_now() + timedelta(hours=PICKUP_WINDOW_HOURS))
    reservation_repo.set_ready(conn, waiting["reservation_id"], expires_at)
    book_repo.set_copy_status(conn, copy_id, "RESERVED")
    notification_service.notify(
        conn,
        waiting["user_id"],
        f"Your reserved book \u201c{waiting['title']}\u201d is ready for pickup. "
        f"Borrow it before {expires_at} UTC or the reservation will expire.",
        "RESERVATION_READY",
    )
    return waiting


def _release_held_copy(conn, isbn):
    """A READY_FOR_PICKUP hold ended (expired/cancelled): pass the copy on."""
    held = book_repo.find_reserved_copy(conn, isbn)
    if held:
        dispatch_returned_copy(conn, held["copy_id"], isbn)


def expire_stale(conn):
    """Expire READY_FOR_PICKUP reservations whose 48-hour window has passed."""
    for stale in reservation_repo.list_expired_ready(conn, now_str()):
        reservation_repo.set_status(conn, stale["reservation_id"], "EXPIRED")
        notification_service.notify(
            conn,
            stale["user_id"],
            f"Your reservation for \u201c{stale['title']}\u201d expired because it was not collected in time.",
            "REMINDER",
        )
        _release_held_copy(conn, stale["isbn"])


def fulfill(conn, reservation_id):
    """Called by the loan service when the reserved copy is checked out."""
    reservation_repo.set_status(conn, reservation_id, "FULFILLED")


# ---------------------------------------------------------------- public API
def expire_stale_reservations():
    with transaction() as conn:
        expire_stale(conn)


def reserve(user_id, isbn):
    """BR-02 + BR-03: join the FIFO queue for a fully borrowed title."""
    with transaction() as conn:
        expire_stale(conn)
        user = user_repo.get_by_id(conn, user_id)
        if not user or user["role"] not in BORROWER_ROLES:
            raise ServiceError("Only students and faculty members can reserve books.")
        book = book_repo.get_book(conn, isbn)
        if not book:
            raise ServiceError("Book not found.")

        fine_service.check_borrowing_eligibility(conn, user_id)                # BR-02

        if book_repo.count_available(conn, isbn) > 0:                          # BR-03
            raise ServiceError(
                "A copy is available right now, so reservations are closed. Borrow it instead."
            )
        if book_repo.count_circulating(conn, isbn) == 0:
            raise ServiceError("This title has no circulating copies, so it cannot be reserved.")
        if reservation_repo.find_active_for_user_isbn(conn, user_id, isbn):    # BR-03
            raise ServiceError("You already have an active reservation for this title.")

        reservation_id = reservation_repo.insert(conn, user_id, isbn, now_str())
        reservation = reservation_repo.get(conn, reservation_id)
    return {"reservation_id": reservation_id, "title": book["title"],
            "position": reservation["queue_position"]}


def cancel(user_id, reservation_id):
    with transaction() as conn:
        expire_stale(conn)
        reservation = reservation_repo.get(conn, reservation_id)
        if not reservation or reservation["user_id"] != user_id:
            raise ServiceError("Reservation not found.")
        if reservation["status"] not in ("WAITING", "READY_FOR_PICKUP"):
            raise ServiceError("This reservation is no longer active.")
        reservation_repo.set_status(conn, reservation_id, "CANCELLED")
        if reservation["status"] == "READY_FOR_PICKUP":
            _release_held_copy(conn, reservation["isbn"])
    return reservation


def list_for_user(user_id):
    with connection() as conn:
        return reservation_repo.list_active_for_user(conn, user_id)


def list_queue():
    """All active reservations, grouped by title in FIFO order (librarian view)."""
    with connection() as conn:
        return reservation_repo.list_active(conn)
