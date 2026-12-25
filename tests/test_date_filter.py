import importlib
import re
from datetime import date

import pytest

from database import db, queries

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
ASHA = {"email": "asha@example.com", "password": "password123"}
BAD_DATE = "Enter a valid date."
BAD_ORDER = "The start date must be on or before the end date."
NONE_IN_RANGE = "No expenses in this date range."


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
    return db.create_user("Asha Rao", ASHA["email"], ASHA["password"])


@pytest.fixture
def day(demo_id):
    """Return the ISO date for a day in the month the database was seeded."""
    month = queries.get_recent_transactions(demo_id)[0]["date"][:8]
    return lambda number: f"{month}{number:02d}"


def add_expense(user_id, amount, category="Food", day="2026-01-01", description="Tea"):
    conn = db.get_db()
    conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, day, description),
    )
    conn.commit()
    conn.close()


def profile_page(client, params=None, credentials=DEMO):
    client.post("/login", data=credentials)
    response = client.get("/profile", query_string=params)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def stat_values(html):
    return re.findall(r'class="profile-stat-value">(.*?)<', html)


def row_count(html):
    return html.count('class="profile-tx-row"')


@pytest.mark.parametrize(
    "start, end, count, total",
    [
        (3, None, 6, 280.74),
        (None, 2, 2, 65.50),
        (3, 5, 3, 180.00),
        (4, 4, 1, 35.00),
        (20, 25, 0, 0),
    ],
)
def test_queries_follow_the_range(demo_id, day, start, end, count, total):
    bounds = {
        "date_from": day(start) if start else None,
        "date_to": day(end) if end else None,
    }
    stats = queries.get_summary_stats(demo_id, **bounds)
    rows = queries.get_recent_transactions(demo_id, -1, **bounds)
    breakdown = queries.get_category_breakdown(demo_id, **bounds)

    assert (stats["transaction_count"], stats["total_spent"]) == (count, total)
    assert len(rows) == count
    assert round(sum(item["amount"] for item in breakdown), 2) == total
    assert sum(item["pct"] for item in breakdown) == (100 if count else 0)


def test_other_users_expenses_are_excluded(demo_id, new_id, day):
    add_expense(new_id, 999, "Shopping", day(4), "Not yours")

    stats = queries.get_summary_stats(demo_id, day(4), day(4))
    assert stats == {"total_spent": 35.00, "transaction_count": 1, "top_category": "Health"}
    assert len(queries.get_recent_transactions(demo_id, -1, day(4), day(4))) == 1
    assert len(queries.get_category_breakdown(demo_id, day(4), day(4))) == 1


def test_unfiltered_page(client):
    html = profile_page(client)

    assert stat_values(html) == ["रू346.24", "8", "Bills"]
    assert row_count(html) == 8
    assert "Recent transactions" in html
    assert ">Clear</a>" not in html


def test_filtered_page(client, day):
    html = profile_page(client, {"from": day(3), "to": day(5)})

    assert stat_values(html) == ["रू180.00", "3", "Bills"]
    assert row_count(html) == 3
    assert re.findall(r'class="profile-breakdown-name">(.*?)<', html) == [
        "Bills", "Health", "Entertainment",
    ]
    assert re.findall(r'<progress[^>]*value="(\d+)"', html) == ["67", "19", "14"]
    assert f'name="from" value="{day(3)}"' in html
    assert f'name="to" value="{day(5)}"' in html
    assert ">Transactions</h2>" in html
    assert ">Clear</a>" in html
    assert "Demo User" in html


@pytest.mark.parametrize(
    "param, number, total",
    [("from", 7, "रू40.74"), ("to", 2, "रू65.50")],
)
def test_one_bound(client, day, param, number, total):
    html = profile_page(client, {param: day(number)})

    assert stat_values(html)[:2] == [total, "2"]


def test_empty_range(client, day):
    html = profile_page(client, {"from": day(20), "to": day(25)})

    assert stat_values(html) == ["रू0.00", "0", "—"]
    assert html.count(NONE_IN_RANGE) == 2


def test_filtered_page_lists_more_than_ten(client, new_id):
    for _ in range(12):
        add_expense(new_id, 10)

    assert row_count(profile_page(client, {"from": "2026-01-01"}, ASHA)) == 12
    assert row_count(client.get("/profile").get_data(as_text=True)) == 10


@pytest.mark.parametrize(
    "params, message",
    [
        ({"from": "abc"}, BAD_DATE),
        ({"to": "2026-02-30"}, BAD_DATE),
        ({"from": "2026-01-01", "to": "abc"}, BAD_DATE),
        ({"from": "2026-03-02", "to": "2026-03-01"}, BAD_ORDER),
    ],
)
def test_invalid_input_shows_unfiltered_page(client, params, message):
    html = profile_page(client, params)

    assert message in html
    assert stat_values(html) == ["रू346.24", "8", "Bills"]
    assert 'name="from" value=""' in html
    assert 'name="to" value=""' in html
    assert ">Clear</a>" not in html


def test_blank_values_are_ignored(client):
    html = profile_page(client, {"from": "", "to": "   "})

    assert stat_values(html)[1] == "8"
    assert 'role="alert"' not in html
    assert ">Clear</a>" not in html


def test_surrounding_whitespace_is_stripped(client, day):
    html = profile_page(client, {"from": f"  {day(7)} "})

    assert stat_values(html)[1] == "2"


def test_signed_out_redirects_to_login(client):
    response = client.get("/profile?from=2026-01-01")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_preset_ranges(app_module):
    assert app_module.date_presets(date(2026, 5, 31)) == [
        ("All time", None, None),
        ("This month", "2026-05-01", "2026-05-31"),
        ("Last 3 months", "2026-02-28", "2026-05-31"),
        ("Last 6 months", "2025-11-30", "2026-05-31"),
    ]


@pytest.mark.parametrize("index, count", [(0, 4), (1, 1), (2, 2), (3, 3)])
def test_preset_links(app_module, client, new_id, index, count):
    today = date.today()
    for months in (0, 2, 5, 12):
        add_expense(new_id, 10, day=app_module.months_before(today, months).isoformat())
    label = app_module.date_presets(today)[index][0]

    html = profile_page(client, credentials=ASHA)
    links = dict(
        (text, href.replace("&amp;", "&"))
        for href, text in re.findall(
            r'class="profile-preset" href="([^"]+)"[^>]*>([^<]+)</a>', html
        )
    )
    html = client.get(links[label]).get_data(as_text=True)

    assert row_count(html) == count
    assert re.findall(r'aria-current="true">([^<]+)<', html) == [label]
