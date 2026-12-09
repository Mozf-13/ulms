"""In-app notifications (stored in the ``notifications`` table)."""
from repositories import loan_repo, notification_repo
from repositories.db import connection, now_str, transaction


def notify(conn, user_id, message, ntype):
    """Insert a notification using the caller's connection/transaction."""
    return notification_repo.insert(conn, user_id, message, ntype)


def list_for_user(user_id, limit=20):
    with connection() as conn:
        return notification_repo.list_for_user(conn, user_id, limit)


def unread_count(user_id):
    with connection() as conn:
        return notification_repo.unread_count(conn, user_id)


def mark_read(user_id, notification_id):
    with transaction() as conn:
        notification_repo.mark_read(conn, user_id, notification_id)


def mark_all_read(user_id):
    with transaction() as conn:
        notification_repo.mark_all_read(conn, user_id)


def send_overdue_reminders():
    """Notify every borrower with an overdue loan. Returns how many were sent.

    A reminder is skipped if an identical unread one already exists, so the
    librarian can press the button repeatedly without spamming borrowers.
    """
    sent = 0
    with transaction() as conn:
        for loan in loan_repo.list_overdue(conn, now_str()):
            message = (
                f"Reminder: \u201c{loan['title']}\u201d (Loan #{loan['loan_id']}) was due on "
                f"{loan['due_date']} UTC. Please return it to the library desk."
            )
            if notification_repo.exists_unread(conn, loan["user_id"], "OVERDUE", message):
                continue
            notify(conn, loan["user_id"], message, "OVERDUE")
            sent += 1
    return sent
