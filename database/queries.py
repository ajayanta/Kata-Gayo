"""Read queries for the profile page. Amounts are raw numbers; callers format them."""

from datetime import datetime

from database.db import get_db


def _fetch_all(sql, params):
    conn = get_db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _category_totals(user_id, date_from=None, date_to=None):
    return _fetch_all(
        "SELECT category, SUM(amount) AS total FROM expenses "
        "WHERE user_id = ? AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) "
        "GROUP BY category ORDER BY total DESC, category",
        (user_id, date_from, date_from, date_to, date_to),
    )


def get_user_by_id(user_id):
    """Return the user's name, email and member_since, or None."""
    rows = _fetch_all(
        "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
    )
    if not rows:
        return None

    joined = datetime.strptime(rows[0]["created_at"], "%Y-%m-%d %H:%M:%S")
    return {
        "name": rows[0]["name"],
        "email": rows[0]["email"],
        "member_since": joined.strftime("%B %Y"),
    }


def get_expense(expense_id, user_id):
    """Return the user's expense as a dict, or None."""
    if expense_id > 2**63 - 1:  # too large for SQLite to bind
        return None

    rows = _fetch_all(
        "SELECT id, amount, category, date, description FROM expenses "
        "WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    )
    return dict(rows[0]) if rows else None


def get_summary_stats(user_id, date_from=None, date_to=None):
    """Return total spent, number of expenses and the top category."""
    totals = _fetch_all(
        "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
        "FROM expenses "
        "WHERE user_id = ? AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) ",
        (user_id, date_from, date_from, date_to, date_to),
    )[0]
    categories = _category_totals(user_id, date_from, date_to)

    return {
        "total_spent": round(totals["total"], 2),
        "transaction_count": totals["count"],
        "top_category": categories[0]["category"] if categories else "—",
    }


def get_recent_transactions(user_id, limit=10, date_from=None, date_to=None):
    """Return the user's newest expenses, with ISO dates. A limit of -1 means all."""
    rows = _fetch_all(
        "SELECT id, date, description, category, amount FROM expenses "
        "WHERE user_id = ? AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) "
        "ORDER BY date DESC, id DESC LIMIT ?",
        (user_id, date_from, date_from, date_to, date_to, limit),
    )
    return [dict(row) for row in rows]


def get_category_breakdown(user_id, date_from=None, date_to=None):
    """Return per-category totals, largest first, with percentages adding to 100."""
    rows = _category_totals(user_id, date_from, date_to)
    # Work in whole paise so that halves round up without float error.
    paise = [round(row["total"] * 100) for row in rows]
    total = sum(paise)
    if not total:
        return []

    percents = [(value * 200 + total) // (total * 2) for value in paise]
    percents[0] += 100 - sum(percents)

    return [
        {"name": row["category"], "amount": round(row["total"], 2), "pct": pct}
        for row, pct in zip(rows, percents)
    ]
