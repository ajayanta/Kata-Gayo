import calendar
import os
import re
import secrets
from datetime import date, datetime

from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (  # noqa: F401
    CATEGORIES,
    create_expense,
    create_user,
    get_db,
    get_user_by_email,
    init_db,
    remove_expense,
    seed_db,
    update_expense,
)
from database.queries import (
    get_category_breakdown,
    get_expense,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

MAX_AMOUNT = 10_000_000

with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Formatting                                                          #
# ------------------------------------------------------------------ #


def format_inr(amount):
    """Format a number as rupees with Indian digit grouping."""
    sign = "-" if amount < 0 else ""
    whole, paise = f"{abs(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    if head:
        tail = re.sub(r"\B(?=(\d{2})+$)", ",", head) + "," + tail
    return f"{sign}रू{tail}.{paise}"


def format_date(iso_date):
    """Turn YYYY-MM-DD into the form 08 Dec 2026."""
    return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%d %b %Y")


def parse_date_range(args):
    """Return (date_from, date_to, error). Bounds are ISO strings or None."""
    bounds = []
    for name in ("from", "to"):
        value = args.get(name, "").strip()
        try:
            bounds.append(date.fromisoformat(value).isoformat() if value else None)
        except ValueError:
            return None, None, "Enter a valid date."

    date_from, date_to = bounds
    if date_from and date_to and date_from > date_to:
        return None, None, "The start date must be on or before the end date."
    return date_from, date_to, None


def parse_expense_form(form):
    """Return (expense, error). One of the two is None."""
    amount, category, day, description = (
        form.get(name, "").strip()
        for name in ("amount", "category", "date", "description")
    )

    if not (amount and category and day):
        return None, "Amount, category and date are required."
    if not (
        re.fullmatch(r"[0-9]+(\.[0-9]{1,2})?|\.[0-9]{1,2}", amount)
        and 0 < float(amount) <= MAX_AMOUNT
    ):
        return None, (
            "Enter an amount between रू0.01 and रू1,00,00,000, "
            "with at most 2 decimal places."
        )
    if category not in CATEGORIES:
        return None, "Choose a category from the list."
    try:
        day = date.fromisoformat(day).isoformat()
    except ValueError:
        return None, "Enter a valid date."
    if len(description) > 200:
        return None, "Description must be 200 characters or fewer."

    expense = {
        "amount": float(amount),
        "category": category,
        "date": day,
        "description": description or None,
    }
    return expense, None


def months_before(day, months):
    """Return the same day some months earlier, clamped to that month's length."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def date_presets(today):
    """Return the quick date ranges as (label, date_from, date_to)."""
    month_end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    return [
        ("All time", None, None),
        ("This month", today.replace(day=1).isoformat(), month_end.isoformat()),
        ("Last 3 months", months_before(today, 3).isoformat(), today.isoformat()),
        ("Last 6 months", months_before(today, 6).isoformat(), today.isoformat()),
    ]


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #


@app.route("/")
def landing():
    if session.get("user_id"):
        return redirect(url_for("profile"))
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not (name and email and password and confirm_password):
        error = "All fields are required."
    elif "@" not in email:
        error = "Enter a valid email address."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif password != confirm_password:
        error = "Passwords do not match."
    elif create_user(name, email, password) is None:
        error = "An account with that email already exists."
    else:
        return redirect(url_for("login", registered=1))

    return render_template("register.html", error=error, name=name, email=email)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not (email and password):
        error = "All fields are required."
    else:
        user = get_user_by_email(email)
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            return redirect(url_for("profile"))
        error = "Invalid email or password."

    return render_template("login.html", error=error, email=email)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]

    # User info (shared)
    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for("login"))
    user["initials"] = "".join(part[0] for part in user["name"].split()[:2]).upper()

    date_from, date_to, error = parse_date_range(request.args)
    is_filtered = bool(date_from or date_to)
    limit = -1 if is_filtered else 10

    # >>> SECTION 1: transaction history
    transactions = [
        {
            "id": row["id"],
            "date": format_date(row["date"]),
            "date_iso": row["date"],
            "description": row["description"] or "—",
            "category": row["category"],
            "amount": format_inr(row["amount"]),
        }
        for row in get_recent_transactions(user_id, limit, date_from, date_to)
    ]
    # <<< SECTION 1: transaction history

    # >>> SECTION 2: summary stats
    stats = get_summary_stats(user_id, date_from, date_to)
    stats["total_spent"] = format_inr(stats["total_spent"])
    # <<< SECTION 2: summary stats

    # >>> SECTION 3: category breakdown
    categories = [
        {
            "name": item["name"],
            "amount": format_inr(item["amount"]),
            "percent": item["pct"],
        }
        for item in get_category_breakdown(user_id, date_from, date_to)
    ]
    # <<< SECTION 3: category breakdown

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
        categories=categories,
        date_from=date_from,
        date_to=date_to,
        is_filtered=is_filtered,
        error=error,
        presets=date_presets(date.today()),
        added=request.args.get("added") == "1",
        updated=request.args.get("updated") == "1",
        deleted=request.args.get("deleted") == "1",
    )


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))
    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    error = None
    values = {"date": date.today().isoformat()}
    if request.method == "POST":
        expense, error = parse_expense_form(request.form)
        if expense:
            create_expense(user_id, **expense)
            return redirect(url_for("profile", added=1))
        values = request.form

    return render_template(
        "add_expense.html", categories=CATEGORIES, values=values, error=error
    )


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))
    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    # Ownership is checked before the input, so others' expenses are always 404.
    expense = get_expense(id, user_id)
    if expense is None:
        abort(404)

    error = None
    if request.method == "POST":
        changes, error = parse_expense_form(request.form)
        if changes:
            if not update_expense(id, user_id, **changes):
                abort(404)
            return redirect(url_for("profile", updated=1))
        values = request.form
    else:
        values = {
            "amount": f"{expense['amount']:.2f}",
            "category": expense["category"],
            "date": expense["date"],
            "description": expense["description"] or "",
        }

    return render_template(
        "edit_expense.html",
        expense_id=id,
        categories=CATEGORIES,
        values=values,
        error=error,
    )


@app.route("/expenses/<int:id>/delete", methods=["GET", "POST"])
def delete_expense(id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))
    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    expense = get_expense(id, user_id)
    if expense is None:
        abort(404)

    # Only POST deletes; GET and HEAD must never change data.
    if request.method == "POST":
        if not remove_expense(id, user_id):
            abort(404)
        return redirect(url_for("profile", deleted=1))

    return render_template(
        "delete_expense.html",
        expense_id=id,
        expense={
            "amount": format_inr(expense["amount"]),
            "category": expense["category"],
            "date": format_date(expense["date"]),
            "date_iso": expense["date"],
            "description": expense["description"] or "—",
        },
    )


if __name__ == "__main__":
    app.run(debug=True, port=5001)
