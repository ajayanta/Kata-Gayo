import os
import secrets

from flask import Flask, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (  # noqa: F401
    create_user,
    get_db,
    get_user_by_email,
    init_db,
    seed_db,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

with app.app_context():
    init_db()
    seed_db()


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

    # Sample data mirroring seed_db(); real queries arrive in Step 5.
    user = {
        "name": "Demo User",
        "email": "demo@spendly.com",
        "initials": "DU",
        "member_since": "December 2026",
    }
    stats = {
        "total_spent": "₹6,868.50",
        "transaction_count": 8,
        "top_category": "Shopping",
    }
    transactions = [
        {"date": "08 Dec 2026", "date_iso": "2026-12-08",
         "description": "Dinner with friends",
         "category": "Food", "amount": "₹250.00"},
        {"date": "07 Dec 2026", "date_iso": "2026-12-07",
         "description": "Gift wrapping and cards",
         "category": "Other", "amount": "₹300.00"},
        {"date": "06 Dec 2026", "date_iso": "2026-12-06",
         "description": "New shoes",
         "category": "Shopping", "amount": "₹2,499.00"},
        {"date": "05 Dec 2026", "date_iso": "2026-12-05",
         "description": "Movie and snacks",
         "category": "Entertainment", "amount": "₹799.00"},
        {"date": "04 Dec 2026", "date_iso": "2026-12-04",
         "description": "Pharmacy",
         "category": "Health", "amount": "₹650.00"},
        {"date": "03 Dec 2026", "date_iso": "2026-12-03",
         "description": "Electricity bill",
         "category": "Bills", "amount": "₹1,800.50"},
        {"date": "02 Dec 2026", "date_iso": "2026-12-02",
         "description": "Metro card recharge",
         "category": "Transport", "amount": "₹120.00"},
        {"date": "01 Dec 2026", "date_iso": "2026-12-01",
         "description": "Groceries at local market",
         "category": "Food", "amount": "₹450.00"},
    ]
    categories = [
        {"name": "Shopping", "amount": "₹2,499.00", "percent": 36},
        {"name": "Bills", "amount": "₹1,800.50", "percent": 26},
        {"name": "Entertainment", "amount": "₹799.00", "percent": 12},
        {"name": "Food", "amount": "₹700.00", "percent": 10},
        {"name": "Health", "amount": "₹650.00", "percent": 10},
        {"name": "Other", "amount": "₹300.00", "percent": 4},
        {"name": "Transport", "amount": "₹120.00", "percent": 2},
    ]

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
        categories=categories,
    )


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
