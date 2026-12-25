"""Tests for .claude/specs/06-date-filter-profile-page.md.

Every test runs against its own temporary database: database.db.DB_PATH is
patched before `app` is imported.
"""

import importlib
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import template_rendered

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import db, queries  # noqa: E402

DATE_ERROR = "Enter a valid date."
ORDER_ERROR = "The start date must be on or before the end date."
EMPTY_FILTERED = "No expenses in this date range."
EMPTY_ALL = "No expenses yet."

# Seeded demo expenses, keyed by day of the current month.
SEED = {
    1: "Groceries at local market",
    2: "Metro card recharge",
    3: "Electricity bill",
    4: "Pharmacy",
    5: "Movie and snacks",
    6: "New shoes",
    7: "Gift wrapping and cards",
    8: "Dinner with friends",
}
CATEGORIES = {
    "Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other",
}


# ------------------------------------------------------------------ #
# HTML helpers                                                        #
# ------------------------------------------------------------------ #

def _squash(parts):
    return " ".join(" ".join(parts).split())


class Page(HTMLParser):
    """Just enough structure from a page to check the spec, without relying
    on class names or layout."""

    HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6", "caption"}

    def __init__(self, response, context):
        super().__init__(convert_charrefs=True)
        self.status = response.status_code
        self.html = response.get_data(as_text=True)
        self.context = context
        self.links, self.forms, self.headings = [], [], []
        self.labels = []
        self._text, self._main = [], []
        self._open = []  # (tag, record) for elements whose text is collected
        self._form = None
        self._skip = 0
        self._in_main = 0
        self.feed(self.html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = {key: (value or "") for key, value in attrs}
        position = len(self._text)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "main":
            self._in_main += 1
        elif tag == "form":
            self._form = {
                "attrs": attrs, "inputs": [], "buttons": [], "elements": [],
                "position": position,
            }
            self.forms.append(self._form)

        if self._form is not None:
            self._form["elements"].append((tag, attrs))

        if tag == "input" and self._form is not None:
            wrapped = any(open_tag == "label" for open_tag, _ in self._open)
            self._form["inputs"].append(
                {"attrs": attrs, "wrapped": wrapped, "position": position}
            )
        elif tag in ("a", "button", "label") or tag in self.HEADINGS:
            record = {"attrs": attrs, "parts": [], "position": position}
            self._open.append((tag, record))
            if tag == "a":
                self.links.append(record)
            elif tag == "label":
                self.labels.append(record)
            elif tag == "button" and self._form is not None:
                self._form["buttons"].append(record)
            elif tag in self.HEADINGS:
                self.headings.append(record)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        elif tag == "main":
            self._in_main -= 1
        elif tag == "form":
            self._form = None
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index][0] == tag:
                del self._open[index]
                break

    def handle_data(self, data):
        if self._skip or not data.strip():
            return
        self._text.append(data.strip())
        if self._in_main:
            self._main.append(data.strip())
        for _, record in self._open:
            record["parts"].append(data.strip())

    # -- queries ----------------------------------------------------- #

    @property
    def text(self):
        return _squash(self._text)

    @property
    def body(self):
        """Text of <main> if the layout has one, otherwise the whole page."""
        return _squash(self._main) or self.text

    def position_of(self, needle):
        for index, part in enumerate(self._text):
            if needle in part:
                return index
        raise AssertionError(f"{needle!r} not found in page text")

    @property
    def heading_texts(self):
        return [_squash(h["parts"]) for h in self.headings]

    def links_named(self, name):
        return [a for a in self.links if _squash(a["parts"]) == name]

    def link(self, name):
        found = self.links_named(name)
        assert len(found) == 1, f"Expected exactly one {name!r} link, got {len(found)}"
        return found[0]

    @property
    def filter_form(self):
        for form in self.forms:
            names = {i["attrs"].get("name") for i in form["inputs"]}
            if {"from", "to"} <= names:
                return form
        raise AssertionError("No form with 'from' and 'to' inputs on the page")

    def date_input(self, name):
        for item in self.filter_form["inputs"]:
            if item["attrs"].get("name") == name:
                return item
        raise AssertionError(f"No input named {name!r}")

    def shown(self, descriptions):
        """Which of the given expense descriptions appear on the page."""
        return {d for d in descriptions if d in self.text}


# ------------------------------------------------------------------ #
# Fixtures and helpers                                                #
# ------------------------------------------------------------------ #

@pytest.fixture
def app_module(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    module = importlib.import_module("app")
    # `app` may already be imported, so set up this test's database explicitly.
    db.init_db()
    db.seed_db()
    monkeypatch.setitem(module.app.config, "TESTING", True)
    return module


@pytest.fixture
def client(app_module):
    return app_module.app.test_client()


def login(client, email, password):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302, f"Login failed for {email}"


@pytest.fixture
def demo(client):
    """A client signed in as the seeded demo user."""
    login(client, "demo@spendly.com", "demo123")
    return client


@pytest.fixture
def get_page(app_module):
    """Fetch a URL and return the parsed page with its template context."""

    def _get(client, url="/profile", **params):
        contexts = []

        def record(sender, template, context, **extra):
            contexts.append(context)

        with template_rendered.connected_to(record, app_module.app):
            response = client.get(url, query_string=params or None)
        return Page(response, contexts[-1] if contexts else {})

    return _get


def day(number):
    """ISO date for a day in the month the database was seeded."""
    return date.today().replace(day=number).isoformat()


def bounds(date_from=None, date_to=None):
    """Query parameters for a range given as days of the current month."""
    params = {}
    if date_from is not None:
        params["from"] = day(date_from)
    if date_to is not None:
        params["to"] = day(date_to)
    return params


def seeded(*days):
    return {SEED[d] for d in days}


def user_id_for(email):
    return db.get_user_by_email(email)["id"]


def add_expense(user_id, amount, category, iso_date, description):
    conn = db.get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, iso_date, description),
        )
        conn.commit()
    finally:
        conn.close()


def make_user(name="Other Person", email="other@spendly.com"):
    user_id = db.create_user(name, email, "password123")
    assert user_id is not None, "Could not create test user"
    return user_id


def snapshot():
    conn = db.get_db()
    try:
        return [
            [tuple(r) for r in conn.execute("SELECT * FROM users ORDER BY id")],
            [tuple(r) for r in conn.execute("SELECT * FROM expenses ORDER BY id")],
        ]
    finally:
        conn.close()


def assert_stats(page, total, count, top):
    assert page.status == 200, f"Expected 200, got {page.status}"
    stats = page.context["stats"]
    assert stats["total_spent"] == total, f"Total: {stats['total_spent']} != {total}"
    assert stats["transaction_count"] == count, (
        f"Count: {stats['transaction_count']} != {count}"
    )
    assert stats["top_category"] == top, f"Top: {stats['top_category']} != {top}"
    assert total in page.text, f"{total} is not rendered"
    assert top in page.text, f"Top category {top} is not rendered"


def assert_breakdown(page, names):
    categories = page.context["categories"]
    assert {c["name"] for c in categories} == names, (
        f"Breakdown was {[c['name'] for c in categories]}"
    )
    if names:
        assert sum(c["percent"] for c in categories) == 100, (
            "Breakdown percentages must add up to 100"
        )


def assert_unfiltered_demo(page):
    assert_stats(page, "रू346.24", 8, "Bills")
    assert_breakdown(page, CATEGORIES)
    assert page.shown(SEED.values()) == set(SEED.values()), "Expected all 8 expenses"
    assert "Recent transactions" in page.heading_texts
    assert not page.links_named("Clear"), "No 'Clear' link without a filter"


def current_options(page):
    names = ["All time", "This month", "Last 3 months", "Last 6 months"]
    return [
        name for name in names
        if page.link(name)["attrs"].get("aria-current", "false") != "false"
    ]


def link_range(link):
    query = parse_qs(urlsplit(link["attrs"]["href"]).query)
    return query.get("from", [None])[0], query.get("to", [None])[0]


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    @pytest.mark.parametrize("url", [
        "/profile",
        "/profile?from=2026-01-01",
        "/profile?to=2026-01-31",
        "/profile?from=2026-01-01&to=2026-01-31",
        "/profile?from=abc",
        "/profile?from=2026-02-01&to=2026-01-01",
    ])
    def test_profile_signed_out_redirects_to_login(self, client, url):
        response = client.get(url)

        assert response.status_code == 302, "Expected a redirect"
        assert urlsplit(response.headers["Location"]).path == "/login"
        assert b"Demo User" not in response.data, "No data for signed-out visitors"

    def test_profile_after_logout_redirects_to_login(self, demo):
        demo.get("/logout")
        response = demo.get("/profile", query_string=bounds(3, 5))

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"


# ------------------------------------------------------------------ #
# Filtering                                                           #
# ------------------------------------------------------------------ #

class TestFiltering:
    def test_profile_without_parameters_shows_all_seeded_data(self, demo, get_page):
        assert_unfiltered_demo(get_page(demo))

    @pytest.mark.parametrize("date_from, date_to, total, days, top, categories", [
        (3, 5, "रू180.00", (3, 4, 5), "Bills",
         {"Bills", "Health", "Entertainment"}),
        (7, None, "रू40.74", (7, 8), "Food", {"Food", "Other"}),
        (None, 2, "रू65.50", (1, 2), "Food", {"Food", "Transport"}),
        (6, 6, "रू60.00", (6,), "Shopping", {"Shopping"}),
    ], ids=["day3-to-day5", "from-only", "to-only", "single-day"])
    def test_profile_with_range_filters_all_sections(
        self, demo, get_page, date_from, date_to, total, days, top, categories
    ):
        page = get_page(demo, **bounds(date_from, date_to))

        assert_stats(page, total, len(days), top)
        assert_breakdown(page, categories)
        assert page.shown(SEED.values()) == seeded(*days), "Wrong transactions listed"
        assert len(page.context["transactions"]) == len(days)

    def test_profile_day3_to_day5_hides_categories_outside_range(
        self, demo, get_page
    ):
        page = get_page(demo, **bounds(3, 5))

        for name in CATEGORIES - {"Bills", "Health", "Entertainment"}:
            assert not re.search(rf"\b{name}\b", page.body), (
                f"{name} has no expense in range but appears on the page"
            )

    def test_profile_filtered_percentages_that_round_unevenly_total_100(
        self, client, get_page
    ):
        user_id = make_user()
        for category in ("Food", "Bills", "Health"):
            add_expense(user_id, 10.00, category, "2025-03-10", f"{category} item")
        login(client, "other@spendly.com", "password123")

        page = get_page(client, **{"from": "2025-03-01", "to": "2025-03-31"})

        assert_breakdown(page, {"Food", "Bills", "Health"})

    def test_profile_range_with_no_expenses_shows_empty_state(self, demo, get_page):
        page = get_page(demo, **{"from": "2000-01-01", "to": "2000-01-31"})

        assert_stats(page, "रू0.00", 0, "—")
        assert_breakdown(page, set())
        assert page.shown(SEED.values()) == set()
        assert EMPTY_FILTERED in page.text
        assert EMPTY_ALL not in page.text
        assert "Transactions" in page.heading_texts
        assert page.link("Clear")

    def test_profile_new_user_without_filter_shows_no_expenses_yet(
        self, client, get_page
    ):
        make_user()
        login(client, "other@spendly.com", "password123")

        page = get_page(client)

        assert_stats(page, "रू0.00", 0, "—")
        assert EMPTY_ALL in page.text
        assert EMPTY_FILTERED not in page.text

    @pytest.mark.parametrize("params", [
        {"from": "", "to": ""}, {"from": ""}, {"to": ""},
    ])
    def test_profile_empty_values_are_unfiltered_without_error(
        self, demo, get_page, params
    ):
        page = get_page(demo, **params)

        assert_unfiltered_demo(page)
        assert DATE_ERROR not in page.text

    def test_profile_empty_from_with_to_applies_only_to(self, demo, get_page):
        page = get_page(demo, **{"from": "", "to": day(2)})

        assert_stats(page, "रू65.50", 2, "Food")
        assert DATE_ERROR not in page.text

    def test_profile_filtered_amounts_use_indian_grouping(self, client, get_page):
        user_id = make_user()
        add_expense(user_id, 1234567.50, "Bills", "2025-03-10", "Big bill")
        login(client, "other@spendly.com", "password123")

        page = get_page(client, **{"from": "2025-03-10", "to": "2025-03-10"})

        assert_stats(page, "रू12,34,567.50", 1, "Bills")
        assert "$" not in page.body, "Amounts must never use $"

    @pytest.mark.parametrize("params", [
        {}, {"from": "2000-01-01", "to": "2000-01-02"}, {"from": "abc"},
    ], ids=["unfiltered", "empty-range", "invalid"])
    def test_profile_user_card_is_never_filtered(self, demo, get_page, params):
        conn = db.get_db()
        try:
            conn.execute(
                "UPDATE users SET created_at = ? WHERE email = ?",
                ("2020-03-15 10:00:00", "demo@spendly.com"),
            )
            conn.commit()
        finally:
            conn.close()

        page = get_page(demo, **params)

        for value in ("Demo User", "demo@spendly.com", "March 2020"):
            assert value in page.text, f"User card is missing {value}"


# ------------------------------------------------------------------ #
# Transaction list limit                                              #
# ------------------------------------------------------------------ #

class TestTransactionLimit:
    @pytest.fixture
    def twelve(self, app_module):
        """Demo user with 12 expenses; the four extras are the oldest."""
        extras = [f"Old expense {n}" for n in range(1, 5)]
        user_id = user_id_for("demo@spendly.com")
        for n, description in enumerate(extras, start=1):
            add_expense(user_id, 1.00, "Other", f"2020-01-0{n}", description)
        return extras

    def test_profile_unfiltered_shows_only_10_newest(self, demo, get_page, twelve):
        page = get_page(demo)

        expected = set(SEED.values()) | {twelve[2], twelve[3]}
        assert page.shown(list(SEED.values()) + twelve) == expected
        assert len(page.context["transactions"]) == 10
        assert page.context["stats"]["transaction_count"] == 12

    def test_profile_filtered_lists_more_than_10(self, demo, get_page, twelve):
        page = get_page(demo, **{"from": "2020-01-01", "to": day(8)})

        everything = list(SEED.values()) + twelve
        assert page.shown(everything) == set(everything), "All 12 must be listed"
        assert len(page.context["transactions"]) == 12
        assert_stats(page, "रू350.24", 12, "Bills")


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

class TestValidation:
    def test_profile_from_after_to_shows_message_and_all_data(self, demo, get_page):
        page = get_page(demo, **bounds(5, 3))

        assert ORDER_ERROR in page.text
        assert_unfiltered_demo(page)
        assert current_options(page) == ["All time"]

    @pytest.mark.parametrize("value", [
        "abc",
        "2026-13-01",
        "2026-02-30",
        "31-12-2026",
        "01/02/2026",
        "2026-01-01' OR '1'='1",
        "'; DROP TABLE expenses; --",
        "<script>alert(1)</script>",
        "9" * 5000,
    ], ids=[
        "word", "bad-month", "bad-day", "day-first", "slashes",
        "sql-or", "sql-drop", "script", "very-long",
    ])
    @pytest.mark.parametrize("field", ["from", "to"])
    def test_profile_unreadable_date_shows_message_and_all_data(
        self, demo, get_page, field, value
    ):
        before = snapshot()

        page = get_page(demo, **{field: value})

        assert page.status == 200, "Invalid input must never cause an error page"
        assert DATE_ERROR in page.text
        assert_unfiltered_demo(page)
        assert "<script>alert(1)</script>" not in page.html
        assert snapshot() == before, "The database must be unchanged"

    @pytest.mark.parametrize("bad_field, good_field", [("from", "to"), ("to", "from")])
    def test_profile_one_bad_date_leaves_page_unfiltered(
        self, demo, get_page, bad_field, good_field
    ):
        page = get_page(demo, **{bad_field: "abc", good_field: day(3)})

        assert DATE_ERROR in page.text
        assert_unfiltered_demo(page)

    def test_profile_valid_range_shows_no_error(self, demo, get_page):
        page = get_page(demo, **bounds(3, 5))

        assert DATE_ERROR not in page.text
        assert ORDER_ERROR not in page.text

    @pytest.mark.parametrize("params", [{}, {"from": "2000-01-01"}])
    def test_profile_get_does_not_modify_database(self, demo, get_page, params):
        before = snapshot()

        assert get_page(demo, **params).status == 200

        assert snapshot() == before


# ------------------------------------------------------------------ #
# User isolation                                                      #
# ------------------------------------------------------------------ #

class TestUserIsolation:
    THEIRS = "Secret purchase"

    @pytest.fixture
    def other(self, app_module):
        user_id = make_user()
        for number in (1, 4, 8):
            add_expense(user_id, 999.00, "Shopping", day(number),
                        f"{self.THEIRS} {number}")
        return user_id

    @pytest.mark.parametrize("date_from, date_to, total", [
        (None, None, "रू346.24"),
        (3, 5, "रू180.00"),
        (4, None, "रू160.74"),
        (None, 4, "रू220.50"),
        (8, 8, "रू25.74"),
    ])
    def test_profile_filtered_view_excludes_other_users(
        self, demo, get_page, other, date_from, date_to, total
    ):
        page = get_page(demo, **bounds(date_from, date_to))

        assert self.THEIRS not in page.text
        assert "रू999.00" not in page.text
        assert page.context["stats"]["total_spent"] == total

    def test_profile_user_id_parameter_is_ignored(self, demo, get_page, other):
        page = get_page(demo, **{"user_id": str(other), **bounds(3, 5)})

        assert self.THEIRS not in page.text
        assert_stats(page, "रू180.00", 3, "Bills")

    def test_profile_other_user_sees_only_own_filtered_rows(
        self, client, get_page, other
    ):
        login(client, "other@spendly.com", "password123")

        page = get_page(client, **bounds(3, 5))

        assert_stats(page, "रू999.00", 1, "Shopping")
        assert f"{self.THEIRS} 4" in page.text
        assert page.shown(SEED.values()) == set()


# ------------------------------------------------------------------ #
# Filter form and page furniture                                      #
# ------------------------------------------------------------------ #

class TestFilterForm:
    def test_profile_form_is_get_to_profile_with_labelled_date_inputs(
        self, demo, get_page
    ):
        page = get_page(demo)
        form = page.filter_form

        assert form["attrs"].get("method", "get").lower() == "get"
        assert form["attrs"].get("action") == "/profile"
        for name in ("from", "to"):
            item = page.date_input(name)
            assert item["attrs"].get("type") == "date", f"{name} must be a date input"
            field_id = item["attrs"].get("id")
            labelled = item["wrapped"] or any(
                field_id and label["attrs"].get("for") == field_id
                for label in page.labels
            )
            assert labelled, f"Input {name!r} has no label"

    def test_profile_form_has_apply_button(self, demo, get_page):
        form = get_page(demo).filter_form

        buttons = [
            b for b in form["buttons"]
            if _squash(b["parts"]) == "Apply"
            and b["attrs"].get("type", "submit") == "submit"
        ]
        submits = [
            i for i in form["inputs"]
            if i["attrs"].get("type") == "submit"
            and i["attrs"].get("value") == "Apply"
        ]
        assert buttons or submits, "Expected an 'Apply' submit button"

    def test_profile_form_sits_between_user_card_and_stats(self, demo, get_page):
        page = get_page(demo)

        card = page.position_of("demo@spendly.com")
        first_field = page.date_input("from")["position"]
        total = page.position_of("रू346.24")
        assert card < first_field <= total, "Filter must sit between card and stats"

    def test_profile_quick_options_come_before_date_fields(self, demo, get_page):
        page = get_page(demo)
        first_field = page.date_input("from")["position"]

        for name in ("All time", "This month", "Last 3 months", "Last 6 months"):
            assert page.link(name)["position"] <= first_field, (
                f"{name!r} must come before the date fields"
            )

    def test_profile_form_has_no_inline_styles_or_script_handlers(
        self, demo, get_page
    ):
        form = get_page(demo).filter_form

        for tag, attrs in form["elements"]:
            assert "style" not in attrs, f"Inline style on <{tag}>"
            assert not any(a.startswith("on") for a in attrs), f"JS handler on <{tag}>"

    @pytest.mark.parametrize("date_from, date_to", [(3, 5), (7, None), (None, 2)])
    def test_profile_keeps_applied_dates_filled_in(
        self, demo, get_page, date_from, date_to
    ):
        page = get_page(demo, **bounds(date_from, date_to))

        expected = bounds(date_from, date_to)
        for name in ("from", "to"):
            value = page.date_input(name)["attrs"].get("value", "")
            assert value == expected.get(name, ""), f"{name} field shows {value!r}"

    @pytest.mark.parametrize("date_from, date_to", [(3, 5), (7, None), (None, 2)])
    def test_profile_filtered_has_transactions_heading_and_clear_link(
        self, demo, get_page, date_from, date_to
    ):
        page = get_page(demo, **bounds(date_from, date_to))

        assert "Transactions" in page.heading_texts
        assert "Recent transactions" not in page.heading_texts
        assert page.link("Clear")["attrs"]["href"] == "/profile"

    def test_profile_clear_link_returns_to_unfiltered_page(self, demo, get_page):
        filtered = get_page(demo, **bounds(3, 5))

        page = get_page(demo, filtered.link("Clear")["attrs"]["href"])

        assert_unfiltered_demo(page)
        for name in ("from", "to"):
            assert page.date_input(name)["attrs"].get("value", "") == ""

    def test_profile_css_has_no_hardcoded_hex_colours(self):
        css = (ROOT / "static" / "css" / "profile.css").read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)

        found = re.findall(r":[^;{}]*?(#[0-9a-fA-F]{3,8})\b[^{}]*?[;}]", css)
        assert not found, f"Use CSS variables instead of {found}"


# ------------------------------------------------------------------ #
# Quick options                                                       #
# ------------------------------------------------------------------ #

def freeze_today(monkeypatch, app_module, iso_date):
    """Make `date.today()` inside app.py return a fixed day."""
    fixed = date.fromisoformat(iso_date)

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(fixed.year, fixed.month, fixed.day)

    monkeypatch.setattr(app_module, "date", FrozenDate)


class TestQuickOptions:
    @pytest.mark.parametrize("today, month, three, six", [
        ("2026-12-24", ("2026-12-01", "2026-12-31"), "2026-09-24", "2026-06-24"),
        ("2027-01-15", ("2027-01-01", "2027-01-31"), "2026-10-15", "2026-07-15"),
        ("2027-05-31", ("2027-05-01", "2027-05-31"), "2027-02-28", "2026-11-30"),
        ("2028-05-31", ("2028-05-01", "2028-05-31"), "2028-02-29", "2027-11-30"),
        ("2028-02-10", ("2028-02-01", "2028-02-29"), "2027-11-10", "2027-08-10"),
        ("2027-08-31", ("2027-08-01", "2027-08-31"), "2027-05-31", "2027-02-28"),
    ], ids=[
        "december", "year-crossing", "short-month-clamp", "leap-clamp",
        "leap-february", "six-month-clamp",
    ])
    def test_quick_option_links_set_specified_dates(
        self, app_module, demo, get_page, monkeypatch, today, month, three, six
    ):
        freeze_today(monkeypatch, app_module, today)

        page = get_page(demo)

        assert link_range(page.link("All time")) == (None, None)
        assert link_range(page.link("This month")) == month
        assert link_range(page.link("Last 3 months")) == (three, today)
        assert link_range(page.link("Last 6 months")) == (six, today)
        for name in ("All time", "This month", "Last 3 months", "Last 6 months"):
            assert urlsplit(page.link(name)["attrs"]["href"]).path == "/profile"

    # With today frozen at 2027-05-31: one expense on each side of every boundary.
    DATES = [
        "2026-11-29", "2026-11-30", "2027-02-27", "2027-02-28", "2027-04-30",
        "2027-05-01", "2027-05-31", "2027-06-01",
    ]

    @pytest.mark.parametrize("option, expected", [
        ("All time", DATES),
        ("This month", ["2027-05-01", "2027-05-31"]),
        ("Last 3 months",
         ["2027-02-28", "2027-04-30", "2027-05-01", "2027-05-31"]),
        ("Last 6 months",
         ["2026-11-30", "2027-02-27", "2027-02-28", "2027-04-30",
          "2027-05-01", "2027-05-31"]),
    ])
    def test_quick_option_shows_its_range_and_is_highlighted(
        self, app_module, client, get_page, monkeypatch, option, expected
    ):
        freeze_today(monkeypatch, app_module, "2027-05-31")
        user_id = make_user()
        for iso_date in self.DATES:
            add_expense(user_id, 10.00, "Food", iso_date, f"Item {iso_date}")
        login(client, "other@spendly.com", "password123")

        start = get_page(client)
        page = get_page(client, start.link(option)["attrs"]["href"])

        every = {f"Item {d}" for d in self.DATES}
        assert page.shown(every) == {f"Item {d}" for d in expected}
        assert page.context["stats"]["transaction_count"] == len(expected)
        assert page.context["stats"]["total_spent"] == f"रू{len(expected) * 10}.00"
        assert current_options(page) == [option]

    def test_no_filter_highlights_all_time(self, demo, get_page):
        assert current_options(get_page(demo)) == ["All time"]

    def test_custom_range_highlights_no_quick_option(
        self, app_module, demo, get_page, monkeypatch
    ):
        freeze_today(monkeypatch, app_module, "2027-05-31")

        page = get_page(demo, **{"from": "2027-03-03", "to": "2027-03-09"})

        assert current_options(page) == []

    def test_typed_range_matching_an_option_highlights_it(
        self, app_module, demo, get_page, monkeypatch
    ):
        freeze_today(monkeypatch, app_module, "2027-05-31")

        page = get_page(demo, **{"from": "2027-02-28", "to": "2027-05-31"})

        assert current_options(page) == ["Last 3 months"]


# ------------------------------------------------------------------ #
# Query helpers                                                       #
# ------------------------------------------------------------------ #

class TestQueryBounds:
    @pytest.fixture
    def demo_id(self, app_module):
        demo_id = user_id_for("demo@spendly.com")
        other_id = make_user()
        add_expense(other_id, 999.00, "Shopping", day(4), "Not yours")
        return demo_id

    def test_queries_without_bounds_keep_existing_behaviour(self, demo_id):
        stats = queries.get_summary_stats(demo_id)

        assert stats["total_spent"] == pytest.approx(346.24)
        assert stats["transaction_count"] == 8
        assert len(queries.get_recent_transactions(demo_id)) == 8
        assert len(queries.get_category_breakdown(demo_id)) == 7

    @pytest.mark.parametrize("date_from, date_to, days, total", [
        (3, 5, (3, 4, 5), 180.00),
        (7, None, (7, 8), 40.74),
        (None, 2, (1, 2), 65.50),
        (6, 6, (6,), 60.00),
    ])
    def test_queries_apply_inclusive_bounds_per_user(
        self, demo_id, date_from, date_to, days, total
    ):
        kwargs = {
            "date_from": day(date_from) if date_from else None,
            "date_to": day(date_to) if date_to else None,
        }

        stats = queries.get_summary_stats(demo_id, **kwargs)
        rows = queries.get_recent_transactions(demo_id, **kwargs)
        breakdown = queries.get_category_breakdown(demo_id, **kwargs)

        assert stats["total_spent"] == pytest.approx(total)
        assert stats["transaction_count"] == len(days)
        assert [r["description"] for r in rows] == [
            SEED[d] for d in sorted(days, reverse=True)
        ], "Rows must be the range, newest first"
        assert sum(c["amount"] for c in breakdown) == pytest.approx(total)
        assert sum(c["pct"] for c in breakdown) == 100

    def test_queries_empty_range_return_zero_values(self, demo_id):
        kwargs = {"date_from": "2000-01-01", "date_to": "2000-01-31"}

        assert queries.get_summary_stats(demo_id, **kwargs) == {
            "total_spent": 0, "transaction_count": 0, "top_category": "—",
        }
        assert queries.get_recent_transactions(demo_id, **kwargs) == []
        assert queries.get_category_breakdown(demo_id, **kwargs) == []
