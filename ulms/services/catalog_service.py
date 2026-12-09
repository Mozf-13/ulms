"""Catalog browsing and librarian catalog management."""
import sqlite3

from repositories import book_repo, reservation_repo
from repositories.db import connection, transaction
from services import ServiceError, reservation_service

BORROWER_ROLES = ("STUDENT", "FACULTY")
# Statuses a librarian may set by hand. BORROWED and RESERVED are managed
# automatically by loans and reservations so the queue invariant stays intact.
MANUAL_STATUSES = ("AVAILABLE", "MAINTENANCE", "LOST")


# -------------------------------------------------------------------- browse
def search_for_user(user, query="", category=""):
    """Search the catalog; borrowers also see their own reservation state per title."""
    with connection() as conn:
        books = book_repo.search_books(conn, query, category)
        mine = {}
        if user["role"] in BORROWER_ROLES:
            mine = {
                r["isbn"]: r["status"]
                for r in reservation_repo.list_active_for_user(conn, user["user_id"])
            }
    for book in books:
        book["my_reservation"] = mine.get(book["isbn"])
    return books


def list_categories():
    with connection() as conn:
        return book_repo.list_categories(conn)


def get_book_detail(isbn):
    """A title with stats and all of its copies, or None."""
    with connection() as conn:
        book = book_repo.get_book_with_stats(conn, isbn)
        if not book:
            return None
        book["copies"] = book_repo.list_copies(conn, isbn)
    return book


# ---------------------------------------------------------------- validation
def _clean_book_fields(isbn, title, author, category, publication_year, replacement_cost):
    isbn, title = (isbn or "").strip(), (title or "").strip()
    author, category = (author or "").strip(), (category or "").strip()
    if not (isbn and title and author and category):
        raise ServiceError("ISBN, title, author and category are required.")

    year = None
    if str(publication_year or "").strip():
        try:
            year = int(str(publication_year).strip())
        except ValueError:
            raise ServiceError("Publication year must be a whole number.") from None
        if year < 1500:
            raise ServiceError("Publication year must be 1500 or later.")

    raw_cost = str(replacement_cost or "").strip() or "100"
    try:
        cost = float(raw_cost)
    except ValueError:
        raise ServiceError("Replacement cost must be a number.") from None
    if cost <= 0:
        raise ServiceError("Replacement cost must be greater than zero.")
    return isbn, title, author, category, year, cost


# ------------------------------------------------------------ manage: books
def add_book(isbn, title, author, category, publication_year, replacement_cost):
    fields = _clean_book_fields(isbn, title, author, category, publication_year, replacement_cost)
    with transaction() as conn:
        if book_repo.get_book(conn, fields[0]):
            raise ServiceError("A book with that ISBN already exists.")
        book_repo.insert_book(conn, *fields)
    return fields[0]


def update_book(isbn, title, author, category, publication_year, replacement_cost):
    fields = _clean_book_fields(isbn, title, author, category, publication_year, replacement_cost)
    with transaction() as conn:
        if not book_repo.get_book(conn, fields[0]):
            raise ServiceError("Book not found.")
        book_repo.update_book(conn, *fields)


def delete_book(isbn):
    with transaction() as conn:
        if not book_repo.get_book(conn, isbn):
            raise ServiceError("Book not found.")
        try:
            book_repo.delete_book(conn, isbn)
        except sqlite3.IntegrityError:
            raise ServiceError(
                "This title has loan history and cannot be deleted. "
                "Mark its copies as LOST or MAINTENANCE instead."
            ) from None


# ------------------------------------------------------------ manage: copies
def add_copy(isbn, barcode, condition="GOOD"):
    barcode = (barcode or "").strip()
    condition = (condition or "").strip() or "GOOD"
    if not barcode:
        raise ServiceError("A barcode is required.")
    with transaction() as conn:
        if not book_repo.get_book(conn, isbn):
            raise ServiceError("Book not found.")
        if book_repo.get_copy_by_barcode(conn, barcode):
            raise ServiceError("That barcode is already in use.")
        copy_id = book_repo.insert_copy(conn, isbn, barcode, condition)
        # If people are queued for this title, the new copy goes straight to the first one.
        reservation_service.dispatch_returned_copy(conn, copy_id, isbn)
    return copy_id


def set_copy_status(copy_id, new_status):
    if new_status not in MANUAL_STATUSES:
        raise ServiceError("Status can only be set to AVAILABLE, MAINTENANCE or LOST.")
    with transaction() as conn:
        copy = book_repo.get_copy(conn, copy_id)
        if not copy:
            raise ServiceError("Copy not found.")
        if copy["status"] not in MANUAL_STATUSES:
            raise ServiceError(
                f"A {copy['status']} copy changes status through returns, pickups or "
                "reservation changes, not by hand."
            )
        if copy["status"] == new_status:
            return copy
        if new_status == "AVAILABLE":
            # Back on the shelf: BR-04 still decides whether it is held for the queue.
            reservation_service.dispatch_returned_copy(conn, copy_id, copy["isbn"])
        else:
            book_repo.set_copy_status(conn, copy_id, new_status)
    return copy
