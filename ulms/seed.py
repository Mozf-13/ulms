"""Create ulms.db from schema.sql and load demo data.

Run:  python seed.py      (re-running deletes and rebuilds the database)

Demo story
----------
* Student "Sara Alharbi" holds two books:
    - "Database System Concepts" (ULMS-0004): OVERDUE. Returning it at the desk makes
      trg_after_loan_return issue a fine automatically (BR-06). Until then she is
      blocked from borrowing, renewing and reserving (BR-02).
    - "Clean Code" (ULMS-0003): the only copy, so the title has 0 available copies.
      Faculty can reserve it; when the librarian returns it, the first person in the
      FIFO queue gets it held for 48 hours (BR-03 / BR-04).
"""
import os
from datetime import timedelta

from repositories import book_repo, loan_repo, user_repo
from repositories import db
from services.auth_service import hash_password

USERS = [
    # full_name, email, password, role, university_code, department_major
    ("Layla Hassan", "librarian@ulms.edu", "librarian123", "LIBRARIAN", "L-0001", "Library Services"),
    ("Sara Alharbi", "student@ulms.edu", "student123", "STUDENT", "S-20240001", "Computer Science"),
    ("Dr. Omar Khalid", "faculty@ulms.edu", "faculty123", "FACULTY", "F-1001", "Software Engineering"),
]

BOOKS = [
    # isbn, title, author, category, year, replacement_cost
    ("9780262046305", "Introduction to Algorithms", "Thomas H. Cormen, Charles E. Leiserson, Ronald L. Rivest, Clifford Stein", "Computer Science", 2022, 250.00),
    ("9780132350884", "Clean Code", "Robert C. Martin", "Software Engineering", 2008, 120.00),
    ("9780078022159", "Database System Concepts", "Abraham Silberschatz, Henry F. Korth, S. Sudarshan", "Computer Science", 2019, 180.00),
    ("9781285741550", "Calculus: Early Transcendentals", "James Stewart", "Mathematics", 2015, 220.00),
]

COPIES = [
    # barcode, isbn
    ("ULMS-0001", "9780262046305"),
    ("ULMS-0002", "9780262046305"),
    ("ULMS-0003", "9780132350884"),   # only copy of Clean Code -> will be borrowed
    ("ULMS-0004", "9780078022159"),   # will be borrowed and overdue
    ("ULMS-0005", "9780078022159"),
    ("ULMS-0006", "9781285741550"),
]


def main():
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
        print(f"Removed existing database: {db.DB_PATH}")

    with open(db.SCHEMA_PATH, encoding="utf-8") as handle:
        schema_sql = handle.read()
    conn = db.get_connection()
    conn.executescript(schema_sql)          # tables, indexes and trigger trg_after_loan_return
    conn.close()

    with db.transaction() as conn:
        user_ids = {}
        for full_name, email, password, role, code, dept in USERS:
            user_ids[role] = user_repo.create(
                conn, full_name, email, hash_password(password), role, code, dept
            )

        for book in BOOKS:
            book_repo.insert_book(conn, *book)

        copy_ids = {}
        for barcode, isbn in COPIES:
            copy_ids[barcode] = book_repo.insert_copy(conn, isbn, barcode)

        now = db.utc_now()

        # Overdue loan: 14-day student loan taken ~20.5 days ago, due ~6.5 days ago.
        borrowed = now - timedelta(days=20, hours=12)
        loan_repo.insert(
            conn, user_ids["STUDENT"], copy_ids["ULMS-0004"],
            db.to_db(borrowed), db.to_db(borrowed + timedelta(days=14)), status="OVERDUE",
        )
        book_repo.set_copy_status(conn, copy_ids["ULMS-0004"], "BORROWED")

        # Normal active loan: the last copy of Clean Code, so 0 copies remain available.
        borrowed = now - timedelta(days=2)
        loan_repo.insert(
            conn, user_ids["STUDENT"], copy_ids["ULMS-0003"],
            db.to_db(borrowed), db.to_db(borrowed + timedelta(days=14)),
        )
        book_repo.set_copy_status(conn, copy_ids["ULMS-0003"], "BORROWED")

    print(f"Created {db.DB_PATH}")
    print("\nDemo accounts")
    for full_name, email, password, role, code, _ in USERS:
        print(f"  {role:<9} {email:<20} password: {password:<13} code: {code}")


if __name__ == "__main__":
    main()
