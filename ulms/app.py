"""University Library Management System -- Flask controllers + session RBAC.

Routes only translate HTTP <-> service calls; every business rule lives in
``services/`` and every SQL statement in ``repositories/``.
"""
import os
import secrets
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from markupsafe import Markup

from repositories.db import DB_PATH
from services import (ServiceError, auth_service, catalog_service, fine_service,
                      loan_service, notification_service, reservation_service)

BORROWER_ROLES = ("STUDENT", "FACULTY")

app = Flask(__name__)
app.secret_key = os.environ.get("ULMS_SECRET_KEY", "dev-only-secret-change-me")


# ------------------------------------------------------------ security helpers
def _csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


app.jinja_env.globals["csrf_input"] = lambda: Markup(
    f'<input type="hidden" name="_csrf" value="{_csrf_token()}">'
)


@app.before_request
def protect_and_load_user():
    if request.method == "POST":
        sent = request.form.get("_csrf", "")
        if not sent or not secrets.compare_digest(sent, session.get("_csrf", "")):
            abort(400, "Your session token is missing or invalid. Reload the page and try again.")

    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = auth_service.get_user(user_id)
        if g.user is None:          # account vanished (e.g. database re-seeded)
            session.clear()


@app.context_processor
def inject_template_globals():
    unread = 0
    if g.get("user") and g.user["role"] in BORROWER_ROLES:
        unread = notification_service.unread_count(g.user["user_id"])
    return {"current_user": g.get("user"), "unread_count": unread,
            "BORROWER_ROLES": BORROWER_ROLES}


def roles_required(*roles):
    """Session-based RBAC: the user must be signed in and hold one of ``roles``."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("login"))
            if roles and g.user["role"] not in roles:
                flash("You do not have permission to open that page.", "danger")
                return redirect(url_for("home"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def login_required(view):
    return roles_required()(view)


def housekeeping():
    """Keep derived states fresh before rendering a page."""
    reservation_service.expire_stale_reservations()
    loan_service.sync_overdue_status()


def redirect_back(default_endpoint, **values):
    target = request.form.get("next", "")
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return redirect(target)
    return redirect(url_for(default_endpoint, **values))


# ----------------------------------------------------------------- auth routes
@app.route("/")
def home():
    if g.user is None:
        return redirect(url_for("login"))
    return redirect(url_for("desk" if g.user["role"] == "LIBRARIAN" else "catalog"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            user = auth_service.authenticate(request.form.get("email"), request.form.get("password"))
        except ServiceError as exc:
            flash(str(exc), "danger")
            return render_template("login.html"), 401
        session.clear()
        session["user_id"] = user["user_id"]
        flash(f"Welcome back, {user['full_name']}.", "success")
        return redirect(url_for("home"))
    if g.user is not None:
        return redirect(url_for("home"))
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("login"))


# -------------------------------------------------------------------- catalog
@app.route("/catalog")
@login_required
def catalog():
    housekeeping()
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    eligibility = None
    if g.user["role"] in BORROWER_ROLES:
        eligibility = fine_service.eligibility_status(g.user["user_id"])
    return render_template(
        "catalog.html",
        books=catalog_service.search_for_user(g.user, query, category),
        categories=catalog_service.list_categories(),
        q=query, category=category, eligibility=eligibility,
    )


# ------------------------------------------------------------ borrower actions
@app.post("/borrow/<isbn>")
@roles_required(*BORROWER_ROLES)
def borrow(isbn):
    try:
        loan = loan_service.borrow_book(g.user["user_id"], isbn)
        flash(f"You borrowed \u201c{loan['title']}\u201d. It is due on {loan['due_date']} UTC.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect_back("catalog")


@app.post("/reserve/<isbn>")
@roles_required(*BORROWER_ROLES)
def reserve(isbn):
    try:
        result = reservation_service.reserve(g.user["user_id"], isbn)
        flash(f"You joined the queue for \u201c{result['title']}\u201d at position {result['position']}.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect_back("catalog")


@app.post("/reservations/<int:reservation_id>/cancel")
@roles_required(*BORROWER_ROLES)
def cancel_reservation(reservation_id):
    try:
        reservation = reservation_service.cancel(g.user["user_id"], reservation_id)
        flash(f"Your reservation for \u201c{reservation['title']}\u201d was cancelled.", "info")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect_back("dashboard")


@app.post("/loans/<int:loan_id>/renew")
@roles_required(*BORROWER_ROLES)
def renew(loan_id):
    try:
        result = loan_service.renew_loan(g.user["user_id"], loan_id)
        flash(f"\u201c{result['title']}\u201d was renewed. New due date: {result['due_date']} UTC.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect_back("dashboard")


@app.route("/dashboard")
@roles_required(*BORROWER_ROLES)
def dashboard():
    housekeeping()
    user_id = g.user["user_id"]
    return render_template(
        "borrower_dashboard.html",
        policy=loan_service.get_policy(g.user["role"]),
        eligibility=fine_service.eligibility_status(user_id),
        active_loans=loan_service.list_active_for_user(user_id),
        history=loan_service.list_history_for_user(user_id),
        reservations=reservation_service.list_for_user(user_id),
        fines=fine_service.list_for_user(user_id),
        notifications=notification_service.list_for_user(user_id),
    )


@app.post("/notifications/read")
@roles_required(*BORROWER_ROLES)
def mark_notifications_read():
    notification_service.mark_all_read(g.user["user_id"])
    return redirect_back("dashboard")


# -------------------------------------------------------------- librarian desk
@app.route("/desk")
@roles_required("LIBRARIAN")
def desk():
    housekeeping()
    return render_template(
        "librarian_desk.html",
        loans=loan_service.list_active_loans(),
        fines=fine_service.list_unpaid(),
        queue=reservation_service.list_queue(),
        borrowers=auth_service.list_borrowers(),
    )


@app.post("/desk/checkout")
@roles_required("LIBRARIAN")
def desk_checkout():
    try:
        loan = loan_service.checkout_by_barcode(
            request.form.get("university_code"), request.form.get("barcode")
        )
        flash(f"Checked out \u201c{loan['title']}\u201d to {loan['borrower_name']}. "
              f"Due {loan['due_date']} UTC.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("desk"))


@app.post("/desk/return")
@roles_required("LIBRARIAN")
def desk_return():
    try:
        result = loan_service.return_book(request.form.get("barcode"))
        flash(f"Returned \u201c{result['title']}\u201d from {result['borrower_name']}.", "success")
        if result["fine_amount"]:
            flash(f"Late return: a fine of {result['fine_amount']:.2f} SAR was issued "
                  f"automatically (BR-06).", "warning")
        if result["reserved_for"]:
            flash(f"The copy is now held for {result['reserved_for']} for 48 hours (BR-04). "
                  f"A notification was sent.", "info")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("desk"))


@app.post("/desk/fines/<int:fine_id>/pay")
@roles_required("LIBRARIAN")
def desk_pay_fine(fine_id):
    try:
        fine = fine_service.pay_fine(fine_id)
        flash(f"Recorded payment of {fine['amount']:.2f} SAR from {fine['user_name']}.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("desk"))


@app.post("/desk/reminders")
@roles_required("LIBRARIAN")
def desk_send_reminders():
    sent = notification_service.send_overdue_reminders()
    flash(f"Sent {sent} overdue reminder(s)." if sent else "No new overdue reminders to send.",
          "success" if sent else "info")
    return redirect(url_for("desk"))


# ------------------------------------------------------------ catalog management
@app.route("/manage")
@roles_required("LIBRARIAN")
def manage_catalog():
    housekeeping()
    isbn = request.args.get("isbn", "").strip()
    selected = catalog_service.get_book_detail(isbn) if isbn else None
    return render_template(
        "manage_catalog.html",
        books=catalog_service.search_for_user(g.user, request.args.get("q", "").strip()),
        q=request.args.get("q", "").strip(),
        selected=selected,
    )


def _book_form():
    form = request.form
    return (form.get("isbn"), form.get("title"), form.get("author"), form.get("category"),
            form.get("publication_year"), form.get("replacement_cost"))


@app.post("/manage/books/add")
@roles_required("LIBRARIAN")
def manage_add_book():
    try:
        isbn = catalog_service.add_book(*_book_form())
        flash("Book added. Add at least one copy so it can be borrowed.", "success")
        return redirect(url_for("manage_catalog", isbn=isbn))
    except ServiceError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("manage_catalog"))


@app.post("/manage/books/<isbn>/update")
@roles_required("LIBRARIAN")
def manage_update_book(isbn):
    form = request.form
    try:
        catalog_service.update_book(isbn, form.get("title"), form.get("author"),
                                    form.get("category"), form.get("publication_year"),
                                    form.get("replacement_cost"))
        flash("Book details saved.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("manage_catalog", isbn=isbn))


@app.post("/manage/books/<isbn>/delete")
@roles_required("LIBRARIAN")
def manage_delete_book(isbn):
    try:
        catalog_service.delete_book(isbn)
        flash("Book deleted.", "success")
        return redirect(url_for("manage_catalog"))
    except ServiceError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("manage_catalog", isbn=isbn))


@app.post("/manage/books/<isbn>/copies/add")
@roles_required("LIBRARIAN")
def manage_add_copy(isbn):
    try:
        catalog_service.add_copy(isbn, request.form.get("barcode"), request.form.get("condition"))
        flash("Copy added.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("manage_catalog", isbn=isbn))


@app.post("/manage/copies/<int:copy_id>/status")
@roles_required("LIBRARIAN")
def manage_copy_status(copy_id):
    isbn = request.form.get("isbn", "")
    try:
        catalog_service.set_copy_status(copy_id, request.form.get("status"))
        flash("Copy status updated.", "success")
    except ServiceError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("manage_catalog", isbn=isbn))


if __name__ == "__main__":
    if not os.path.exists(DB_PATH):
        raise SystemExit(f"Database not found at {DB_PATH}. Run `python seed.py` first.")
    app.run(debug=True)
