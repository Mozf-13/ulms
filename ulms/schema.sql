PRAGMA foreign_keys = ON;

CREATE TABLE users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('STUDENT', 'FACULTY', 'LIBRARIAN')),
    university_code TEXT NOT NULL UNIQUE,
    department_major TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE books (
    isbn TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    author TEXT NOT NULL,
    category TEXT NOT NULL,
    publication_year INTEGER CHECK (publication_year >= 1500),
    replacement_cost REAL NOT NULL DEFAULT 100.00 CHECK (replacement_cost > 0)
);

CREATE TABLE book_copies (
    copy_id INTEGER PRIMARY KEY AUTOINCREMENT,
    isbn TEXT NOT NULL,
    barcode TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'AVAILABLE'
        CHECK (status IN ('AVAILABLE', 'BORROWED', 'RESERVED', 'MAINTENANCE', 'LOST')),
    condition TEXT NOT NULL DEFAULT 'GOOD',
    FOREIGN KEY (isbn) REFERENCES books(isbn) ON DELETE CASCADE
);

CREATE TABLE loans (
    loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    copy_id INTEGER NOT NULL,
    borrow_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    due_date DATETIME NOT NULL,
    return_date DATETIME,
    renewal_count INTEGER NOT NULL DEFAULT 0 CHECK (renewal_count >= 0 AND renewal_count <= 1),
    status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE', 'RETURNED', 'OVERDUE')),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE RESTRICT,
    FOREIGN KEY (copy_id) REFERENCES book_copies(copy_id) ON DELETE RESTRICT
);

CREATE TABLE reservations (
    reservation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    isbn TEXT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME,
    status TEXT NOT NULL DEFAULT 'WAITING'
        CHECK (status IN ('WAITING', 'READY_FOR_PICKUP', 'FULFILLED', 'EXPIRED', 'CANCELLED')),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (isbn) REFERENCES books(isbn) ON DELETE CASCADE
);

CREATE TABLE fines (
    fine_id INTEGER PRIMARY KEY AUTOINCREMENT,
    loan_id INTEGER NOT NULL UNIQUE,
    amount REAL NOT NULL CHECK (amount > 0),
    issued_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    paid_date DATETIME,
    status TEXT NOT NULL DEFAULT 'UNPAID' CHECK (status IN ('UNPAID', 'PAID')),
    FOREIGN KEY (loan_id) REFERENCES loans(loan_id) ON DELETE CASCADE
);

CREATE TABLE notifications (
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    message TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('OVERDUE', 'RESERVATION_READY', 'REMINDER')),
    sent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE INDEX idx_book_copies_isbn ON book_copies(isbn);
CREATE INDEX idx_loans_user_id ON loans(user_id);
CREATE INDEX idx_reservations_isbn_status ON reservations(isbn, status);

-- Trigger enforcing BR-06: Automatic Overdue Fine Calculation on Return
CREATE TRIGGER trg_after_loan_return
AFTER UPDATE OF return_date ON loans
FOR EACH ROW
WHEN NEW.return_date IS NOT NULL
 AND OLD.return_date IS NULL
 AND julianday(NEW.return_date) > julianday(NEW.due_date)
BEGIN
    INSERT INTO fines (loan_id, amount, issued_date, status)
    VALUES (
        NEW.loan_id,
        MIN(
            (
                CAST((julianday(NEW.return_date) - julianday(NEW.due_date)) AS INTEGER) +
                ((julianday(NEW.return_date) - julianday(NEW.due_date)) >
                 CAST((julianday(NEW.return_date) - julianday(NEW.due_date)) AS INTEGER))
            ) * 2.00,
            (SELECT b.replacement_cost
             FROM books b
             JOIN book_copies bc ON b.isbn = bc.isbn
             WHERE bc.copy_id = NEW.copy_id)
        ),
        NEW.return_date,
        'UNPAID'
    );

    INSERT INTO notifications (user_id, message, type)
    VALUES (
        NEW.user_id,
        'Overdue fine issued for Loan #' || NEW.loan_id || '. Please settle at the library desk.',
        'OVERDUE'
    );
END;
