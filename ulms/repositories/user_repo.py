"""Data access for the ``users`` table."""
from .db import fetch_all, fetch_one


def get_by_id(conn, user_id):
    return fetch_one(conn, "SELECT * FROM users WHERE user_id = ?", (user_id,))


def get_by_email(conn, email):
    return fetch_one(conn, "SELECT * FROM users WHERE email = ?", (email,))


def get_by_university_code(conn, university_code):
    return fetch_one(
        conn, "SELECT * FROM users WHERE university_code = ?", (university_code,)
    )


def list_borrowers(conn):
    return fetch_all(
        conn,
        """SELECT user_id, full_name, university_code, role
           FROM users WHERE role IN ('STUDENT', 'FACULTY')
           ORDER BY full_name""",
    )


def create(conn, full_name, email, password_hash, role, university_code,
           department_major=None):
    cur = conn.execute(
        """INSERT INTO users
               (full_name, email, password_hash, role, university_code, department_major)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (full_name, email, password_hash, role, university_code, department_major),
    )
    return cur.lastrowid
