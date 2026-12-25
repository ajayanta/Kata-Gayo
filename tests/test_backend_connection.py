import importlib
import re

import pytest

from database import db, queries

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
CATEGORIES = {
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
}


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    # Patch before importing app: the import initialises and seeds the database.
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    module = importlib.import_module("app")
    db.init_db()
    db.seed_db()
    module.app.config["TESTING"] = True
    return module


@pytest.fixture
def client(app_module):
    return app_module.app.test_client()


@pytest.fixture
def demo_id(app_module):
    return db.get_user_by_email(DEMO["email"])["id"]


@pytest.fixture
def new_id(app_module):
    return db.create_user("Asha Rao", "asha@example.com", "password123")


def add_expense(user_id, amount, category="Food", day="2026-01-01", description="Tea"):
    conn = db.get_db()
    conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, day, description),
    )
    conn.commit()
    conn.close()


def profile_page(client, credentials=DEMO):
    client.post("/login", data=credentials)
    response = client.get("/profile")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_user_by_id(demo_id):
    user = queries.get_user_by_id(demo_id)
    assert user["name"] == "Demo User"
    assert user["email"] == DEMO["email"]
    assert re.fullmatch(r"[A-Z][a-z]+ \d{4}", user["member_since"])
    assert "password_hash" not in user


def test_missing_user(app_module):
    assert queries.get_user_by_id(999) is None


def test_summary_stats(demo_id):
    assert queries.get_summary_stats(demo_id) == {
        "total_spent": 346.24,
        "transaction_count": 8,
        "top_category": "Bills",
    }


def test_summary_stats_without_expenses(new_id):
    assert queries.get_summary_stats(new_id) == {
        "total_spent": 0,
        "transaction_count": 0,
        "top_category": "—",
    }


def test_recent_transactions_newest_first(demo_id):
    rows = queries.get_recent_transactions(demo_id)
    assert len(rows) == 8
    assert set(rows[0]) == {"id", "date", "description", "category", "amount"}
    assert [r["date"] for r in rows] == sorted((r["date"] for r in rows), reverse=True)


def test_category_breakdown(demo_id):
    rows = queries.get_category_breakdown(demo_id)
    assert [(r["name"], r["pct"]) for r in rows] == [
        ("Bills", 35),
        ("Food", 21),
        ("Shopping", 17),
        ("Health", 10),
        ("Entertainment", 7),
        ("Transport", 6),
        ("Other", 4),
    ]


def test_no_expenses_gives_empty_lists(new_id):
    assert queries.get_recent_transactions(new_id) == []
    assert queries.get_category_breakdown(new_id) == []


def test_rounding_remainder_goes_to_largest(new_id):
    for category in ("Food", "Bills", "Other"):
        add_expense(new_id, 10, category)
    assert [r["pct"] for r in queries.get_category_breakdown(new_id)] == [34, 33, 33]


@pytest.mark.parametrize(
    "amount, expected",
    [
        (0, "रू0.00"),
        (999, "रू999.00"),
        (1000, "रू1,000.00"),
        (123456.78, "रू1,23,456.78"),
        (12345678.9, "रू1,23,45,678.90"),
    ],
)
def test_format_inr(app_module, amount, expected):
    assert app_module.format_inr(amount) == expected


def test_signed_out_redirects(client):
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_demo_profile(client):
    page = profile_page(client)
    assert "Demo User" in page and DEMO["email"] in page
    values = re.findall(r'class="profile-stat-value">(.*?)<', page)
    assert values == ["रू346.24", "8", "Bills"]
    dates = re.findall(r'<time datetime="([\d-]+)">', page)
    assert len(dates) == 8 and dates == sorted(dates, reverse=True)
    names = re.findall(r'class="profile-breakdown-name">(.*?)<', page)
    assert set(names) == CATEGORIES


def test_new_user_sees_empty_page_and_no_one_elses_data(client, new_id):
    page = profile_page(
        client, {"email": "asha@example.com", "password": "password123"}
    )
    assert "Asha Rao" in page and ">AR<" in page
    values = re.findall(r'class="profile-stat-value">(.*?)<', page)
    assert values == ["रू0.00", "0", "—"]
    assert page.count("No expenses yet.") == 2
    assert "Electricity bill" not in page


def test_new_expense_appears_and_list_is_limited(client, demo_id):
    profile_page(client)
    for _ in range(3):
        add_expense(demo_id, 100, day="2099-01-01", description="Fresh")
    page = client.get("/profile").get_data(as_text=True)
    assert "Fresh" in page
    assert page.count('class="profile-tx-row"') == 10
    values = re.findall(r'class="profile-stat-value">(.*?)<', page)
    assert values[:2] == ["रू646.24", "11"]


def test_null_description(client, demo_id):
    add_expense(demo_id, 1, day="2099-01-01", description=None)
    page = profile_page(client)
    assert "<td>None</td>" not in page
    assert "<td>—</td>" in page


def test_deleted_user_is_signed_out(client):
    with client.session_transaction() as session:
        session["user_id"] = 999
    response = client.get("/profile")
    assert response.headers["Location"] == "/login"
    assert client.get("/login").status_code == 200
