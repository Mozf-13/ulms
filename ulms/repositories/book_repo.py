"""Data access for ``books`` and ``book_copies``."""
from .db import fetch_all, fetch_one, scalar

_BOOK_WITH_STATS = """
    SELECT b.*,
        (SELECT COUNT(*) FROM book_copies c
          WHERE c.isbn = b.isbn) AS total_copies,
        (SELECT COUNT(*) FROM book_copies c
          WHERE c.isbn = b.isbn AND c.status = 'AVAILABLE') AS available_copies,
        (SELECT COUNT(*) FROM reservations r
          WHERE r.isbn = b.isbn AND r.status = 'WAITING') AS waiting_count
    FROM books b
"""


# --------------------------------------------------------------------- books
def search_books(conn, query="", category=""):
    sql = _BOOK_WITH_STATS + " WHERE 1 = 1"
    params = []
    if query:
        like = f"%{query}%"
        sql += " AND (b.title LIKE ? OR b.author LIKE ? OR b.isbn LIKE ?)"
        params += [like, like, like]
    if category:
        sql += " AND b.category = ?"
        params.append(category)
    sql += " ORDER BY b.title COLLATE NOCASE"
    return fetch_all(conn, sql, params)


def get_book(conn, isbn):
    return fetch_one(conn, "SELECT * FROM books WHERE isbn = ?", (isbn,))


def get_book_with_stats(conn, isbn):
    return fetch_one(conn, _BOOK_WITH_STATS + " WHERE b.isbn = ?", (isbn,))


def list_categories(conn):
    rows = fetch_all(conn, "SELECT DISTINCT category FROM books ORDER BY category COLLATE NOCASE")
    return [r["category"] for r in rows]


def insert_book(conn, isbn, title, author, category, publication_year, replacement_cost):
    conn.execute(
        """INSERT INTO books (isbn, title, author, category, publication_year, replacement_cost)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (isbn, title, author, category, publication_year, replacement_cost),
    )


def update_book(conn, isbn, title, author, category, publication_year, replacement_cost):
    conn.execute(
        """UPDATE books
           SET title = ?, author = ?, category = ?, publication_year = ?, replacement_cost = ?
           WHERE isbn = ?""",
        (title, author, category, publication_year, replacement_cost, isbn),
    )


def delete_book(conn, isbn):
    conn.execute("DELETE FROM books WHERE isbn = ?", (isbn,))


# -------------------------------------------------------------------- copies
def get_copy(conn, copy_id):
    return fetch_one(conn, "SELECT * FROM book_copies WHERE copy_id = ?", (copy_id,))


def get_copy_by_barcode(conn, barcode):
    return fetch_one(conn, "SELECT * FROM book_copies WHERE barcode = ?", (barcode,))


def list_copies(conn, isbn):
    """Copies of a title, with the current borrower (if on loan)."""
    return fetch_all(
        conn,
        """SELECT c.*, u.full_name AS borrower_name, l.due_date
           FROM book_copies c
           LEFT JOIN loans l ON l.copy_id = c.copy_id AND l.return_date IS NULL
           LEFT JOIN users u ON u.user_id = l.user_id
           WHERE c.isbn = ?
           ORDER BY c.copy_id""",
        (isbn,),
    )


def insert_copy(conn, isbn, barcode, condition="GOOD", status="AVAILABLE"):
    cur = conn.execute(
        "INSERT INTO book_copies (isbn, barcode, status, condition) VALUES (?, ?, ?, ?)",
        (isbn, barcode, status, condition),
    )
    return cur.lastrowid


def set_copy_status(conn, copy_id, status):
    conn.execute("UPDATE book_copies SET status = ? WHERE copy_id = ?", (status, copy_id))


def count_available(conn, isbn):
    return scalar(
        conn,
        "SELECT COUNT(*) FROM book_copies WHERE isbn = ? AND status = 'AVAILABLE'",
        (isbn,),
    )


def count_circulating(conn, isbn):
    """Copies that could ever come back into circulation (everything except LOST)."""
    return scalar(
        conn,
        "SELECT COUNT(*) FROM book_copies WHERE isbn = ? AND status <> 'LOST'",
        (isbn,),
    )


def find_available_copy(conn, isbn):
    return fetch_one(
        conn,
        "SELECT * FROM book_copies WHERE isbn = ? AND status = 'AVAILABLE' ORDER BY copy_id LIMIT 1",
        (isbn,),
    )


def find_reserved_copy(conn, isbn):
    """A copy currently held on the shelf for a READY_FOR_PICKUP reservation."""
    return fetch_one(
        conn,
        "SELECT * FROM book_copies WHERE isbn = ? AND status = 'RESERVED' ORDER BY copy_id LIMIT 1",
        (isbn,),
    )
