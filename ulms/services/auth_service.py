"""Authentication helpers (password check, user lookup)."""
from werkzeug.security import check_password_hash, generate_password_hash

from repositories import user_repo
from repositories.db import connection
from services import ServiceError

BORROWER_ROLES = ("STUDENT", "FACULTY")


def hash_password(password):
    return generate_password_hash(password)


def _public(user):
    """Never hand the password hash to the web layer or the templates."""
    return {key: value for key, value in user.items() if key != "password_hash"}


def authenticate(email, password):
    with connection() as conn:
        user = user_repo.get_by_email(conn, (email or "").strip().lower())
    if not user or not check_password_hash(user["password_hash"], password or ""):
        raise ServiceError("Invalid email or password.")
    return _public(user)


def get_user(user_id):
    with connection() as conn:
        user = user_repo.get_by_id(conn, user_id)
    return _public(user) if user else None


def list_borrowers():
    with connection() as conn:
        return user_repo.list_borrowers(conn)
