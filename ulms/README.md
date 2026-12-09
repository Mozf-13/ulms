# University Library Management System (ULMS)

A runnable prototype built with **Python 3, Flask and SQLite**, organised in four layers:

| Layer | Folder / file | Responsibility |
|---|---|---|
| Presentation | `templates/`, `app.py` | Bootstrap 5 pages, Flask routes, session-based role access (RBAC), CSRF tokens |
| Services | `services/` | All business rules BR-01 to BR-05 and the use-case workflows |
| Repositories | `repositories/` | Plain SQL, one module per table group; no business logic |
| Database | `schema.sql` | Exact DDL plus trigger `trg_after_loan_return` (BR-06) |

## Requirements

* Python 3.9 or newer (tested on 3.12)
* Flask 2.3 or newer (`pip install -r requirements.txt`)

SQLite ships with Python. Bootstrap 5 is loaded from a CDN, so the pages need an internet connection to look styled.

## Setup and run

```bash
# 1. (optional) create a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. install dependencies
pip install -r requirements.txt

# 3. create ulms.db from schema.sql and load the demo data
python seed.py

# 4. start the app
python app.py
```

Open <http://127.0.0.1:5000>. Running `python seed.py` again deletes and rebuilds `ulms.db`, which resets the demo story.

Optional environment variables: `ULMS_DB` (database path) and `ULMS_SECRET_KEY` (session signing key; set a real value outside local demos).

## Demo accounts

| Role | Email | Password | University code |
|---|---|---|---|
| Librarian | `librarian@ulms.edu` | `librarian123` | `L-0001` |
| Student | `student@ulms.edu` | `student123` | `S-20240001` |
| Faculty | `faculty@ulms.edu` | `faculty123` | `F-1001` |

## Seed data

* 4 books, 6 copies (barcodes `ULMS-0001` to `ULMS-0006`).
* The student holds **Database System Concepts** (`ULMS-0004`), which is **overdue**, and **Clean Code** (`ULMS-0003`), the only copy of that title, so it has **0 available copies**.

## Guided demo

1. **BR-02 block.** Sign in as the student and try to borrow, reserve or renew anything. Every action is refused because of the overdue loan. The dashboard shows a "Blocked" banner.
2. **BR-03 FIFO reservation.** Sign in as faculty and open the catalog. Clean Code shows "All copies out", so click **Reserve**. Reserving again is refused (duplicate), and reserving a title that has free copies is refused.
3. **BR-06 automatic fine.** Sign in as the librarian, open **Circulation desk**, and return barcode `ULMS-0004`. The SQLite trigger inserts a fine (2.00 SAR per started day, about 14.00 SAR) and an `OVERDUE` notification. Record the payment from the same page when you like.
4. **BR-04 queue dispatch.** Still as the librarian, return barcode `ULMS-0003`. The faculty reservation becomes `READY_FOR_PICKUP` for 48 hours, the copy becomes `RESERVED`, and a `RESERVATION_READY` notification is created. Sign in as faculty, open **My account** and click **Borrow now**; the reservation becomes `FULFILLED`.
5. **BR-05 renewal.** As faculty, renew a loan from **My account**. A second renewal is refused. Renewal is also refused when someone is waiting in the queue for that title.
6. **BR-01 quotas.** As the student (after step 3), borrow until the third active loan. The fourth is refused. Student loans last 14 days and faculty loans last 30.
7. **BR-02 fines above 35.00 SAR.** Let unpaid fines pass 35.00 SAR (for example by returning a book that is very late); the borrower is blocked until the librarian records payment.

The librarian can also check out a book at the desk (university code plus barcode), send overdue reminders, and manage books and copies under **Manage catalog**.

## Where each business rule lives

| Rule | Enforced in |
|---|---|
| BR-01 quotas and durations | `services/loan_service.py`, Strategy pattern: `StudentLoanPolicy` (3 loans, 14 days) and `FacultyLoanPolicy` (6 loans, 30 days) |
| BR-02 eligibility block | `services/fine_service.py` (`check_borrowing_eligibility`), called by borrow, renew and reserve |
| BR-03 FIFO queue | `services/reservation_service.py` (`reserve`) and `reservation_repo.earliest_waiting` (`ORDER BY created_at ASC`) |
| BR-04 dispatch on return and pickup | `reservation_service.dispatch_returned_copy`, called from `loan_service.return_book` (alias `returnBook`) |
| BR-05 renewal limits | `loan_service.renew_loan` |
| BR-06 overdue fines | SQLite trigger `trg_after_loan_return` in `schema.sql`; no Python code computes the stored fine |

## Design notes

* **Timestamps are UTC** strings in `YYYY-MM-DD HH:MM:SS` (the format of `CURRENT_TIMESTAMP`), so the trigger's `julianday()` maths and the Python comparisons agree.
* **Atomic operations.** Each service call runs in one `BEGIN IMMEDIATE` transaction (`repositories/db.py`) with foreign keys on, so a return, its fine, its notification and its queue dispatch succeed or fail together.
* **Reservations and copies.** The schema has no column linking a reservation to a physical copy, so the code keeps this invariant: the number of `RESERVED` copies of a title equals the number of `READY_FOR_PICKUP` reservations for it. Copies of a title are interchangeable. Because of this, librarians can only set a copy to `AVAILABLE`, `MAINTENANCE` or `LOST` by hand; `BORROWED` and `RESERVED` are managed automatically.
* **Reservation expiry.** A `READY_FOR_PICKUP` reservation that is not collected within 48 hours becomes `EXPIRED` the next time a page loads or a write happens, and the held copy goes to the next person in the queue (or back to `AVAILABLE`).
* **Small additions beyond the brief.** Reservations are refused for a title whose copies are all `LOST` (the queue could never move). Librarians cannot borrow. Adding a copy, or restoring one from maintenance, goes to the waiting queue first.
* Fines are only created when a book is returned (that is what the trigger does). While a loan is overdue, the dashboard and desk show a projected fine, and BR-02 already blocks the borrower.
* This is a prototype: there is no registration page, password reset or payment gateway. Use a proper secret key and a production server before exposing it anywhere.
