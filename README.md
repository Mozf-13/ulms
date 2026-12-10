# University Library Management System (ULMS)

An end-to-end Software Engineering Lab project implementing a role-based University Library Management System using **Python (Flask)**, **Bootstrap 5**, and a **3NF SQLite 3** relational database with automated overdue penalty triggers.

## Team Members
* **Mohammed Alswat** — GitHub: [@Mozf-13](https://github.com/Mozf-13)
* **Abdullah Alghamdi** — GitHub: [@Bogmd-7](https://github.com/Bogmd-7)

**Course:** Software Engineering Lab | **Instructor:** Dr. Riyadh Abd Mullah | **Year:** 2026

---

## Repository Structure
* `ulms/` — Working Flask prototype, 3NF SQLite schema & triggers, services/repositories, UI templates, and `pytest` test suite.
* `docs/` — Complete SDLC Engineering Portfolio (`PDF`), Defense Presentation (`PPTX`), and UML 2.5 diagrams.

---

## Key Features & Business Rules
* **Role-Based Access Control (RBAC):** Student, Faculty, and Librarian roles secured with `PBKDF2-SHA256` password hashing.
* **Borrowing Quotas & Durations:** Students (`3` books / `14` days) and Faculty (`6` books / `30` days).
* **Automated Overdue Fines:** SQLite trigger (`trg_after_loan_return`) automatically calculates `2.00 SAR/day` (capped at book replacement cost) and blocks borrowing if unpaid fines exceed `35.00 SAR`.
* **FIFO Reservation Queue:** Automatically assigns returned copies to the earliest waiting borrower with a `48-hour` pickup window.

---

## Quick Start
1. Navigate to the source folder and install dependencies:
   ```bash
   cd ulms
   pip install flask pytest
Run the application:

Bash
python app.py
Open http://127.0.0.1:5000 in your browser.

Run automated QA tests (10/10 passing):

Bash
pytest
