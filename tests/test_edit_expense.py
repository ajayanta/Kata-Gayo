"""Spec tests for Step 8: Edit Expense (.claude/specs/08-edit-expense.md).

Every test runs against its own temporary database. database.db.DB_PATH is
patched before `app` is imported, because importing it creates and seeds the
database, and the real expense_tracker.db must never be touched.
"""

import inspect
import re
import sys
import tempfile
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import template_rendered

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import db  # noqa: E402

with tempfile.TemporaryDirectory() as _import_dir:
    _real_path = db.DB_PATH
    db.DB_PATH = str(Path(_import_dir) / "import.db")
    try:
        from app import app as flask_app  # noqa: E402
    finally:
        db.DB_PATH = _real_path

from database import queries  # noqa: E402

ADD_URL = "/expenses/add"
DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
OTHER_EMAIL = "other@spendly.com"
OTHER_PASSWORD = "password123"
CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]
BILL = "Electricity bill"

# Seeded descriptions, newest first (days 8 down to 1 of the current month).
SEEDED_NEWEST_FIRST = [
    "Dinner with friends",
    "Gift wrapping and cards",
    "New shoes",
    "Movie and snacks",
    "Pharmacy",
    BILL,
    "Metro card recharge",
    "Groceries at local market",
]

REQUIRED_MSG = "Amount, category and date are required."
AMOUNT_MSG = (
    "Enter an amount between रू0.01 and रू1,00,00,000, " "with at most 2 decimal places."
)
CATEGORY_MSG = "Choose a category from the list."
DATE_MSG = "Enter a valid date."
DESCRIPTION_MSG = "Description must be 200 characters or fewer."
UPDATED_MSG = "Expense updated."
ADDED_MSG = "Expense added."

# 99999 does not exist; 2**63 is one more than SQLite can store.
MISSING_IDS = [99999, 2**63]


# ------------------------------------------------------------------ #
# HTML helper                                                         #
# ------------------------------------------------------------------ #


class Page(HTMLParser):
    """Collects the parts of a page the spec talks about."""

    VOID = {"input", "br", "hr", "img", "meta", "link"}

    def __init__(self, response):
        super().__init__(convert_charrefs=True)
        self.status = response.status_code
        self.html = response.get_data(as_text=True)
        self.tags = []  # (tag, attrs) for every start tag
        self.links = []  # {"attrs", "parts"}
        self.labels = []
        self.buttons = []
        self.options = []
        self.rows = []  # one record per <tr>
        self._text = []
        self._open = []
        self._skip = 0
        self.feed(self.html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = {key: (value or "") for key, value in attrs}
        self.tags.append((tag, attrs))
        if tag in ("script", "style"):
            self._skip += 1
        if tag in self.VOID:
            return
        buckets = {
            "a": self.links,
            "label": self.labels,
            "button": self.buttons,
            "option": self.options,
            "tr": self.rows,
        }
        if tag in buckets:
            record = {"attrs": attrs, "parts": []}
            buckets[tag].append(record)
            self._open.append((tag, record))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index][0] == tag:
                del self._open[index]
                break

    def handle_data(self, data):
        if self._skip or not data.strip():
            return
        self._text.append(data.strip())
        for _, record in self._open:
            record["parts"].append(data.strip())

    @staticmethod
    def words(record):
        return " ".join(" ".join(record["parts"]).split())

    @property
    def text(self):
        return " ".join(" ".join(self._text).split())

    def field(self, name):
        found = [
            (tag, attrs)
            for tag, attrs in self.tags
            if tag in ("input", "select", "textarea") and attrs.get("name") == name
        ]
        assert len(found) == 1, f"Expected one {name!r} field, got {len(found)}"
        return found[0]

    def value(self, name):
        return self.field(name)[1].get("value", "")

    @property
    def category_values(self):
        """Values of the real (non-placeholder) <option> elements."""
        values = [o["attrs"].get("value", self.words(o)) for o in self.options]
        return [v for v in values if v]

    @property
    def selected_category(self):
        for option in self.options:
            if "selected" in option["attrs"]:
                return option["attrs"].get("value", self.words(option))
        return None

    def link(self, name):
        found = [a for a in self.links if self.words(a) == name]
        assert found, f"No link named {name!r} on the page"
        return found[0]["attrs"].get("href")

    @property
    def edit_hrefs(self):
        """The href of every "Edit" link, in page order."""
        return [a["attrs"].get("href") for a in self.links if self.words(a) == "Edit"]

    def row(self, text):
        """The words of the single table row that contains `text`."""
        found = [self.words(r) for r in self.rows if text in self.words(r)]
        assert len(found) == 1, f"Expected one row with {text!r}, got {len(found)}"
        return found[0]


# ------------------------------------------------------------------ #
# Fixtures and helpers                                                #
# ------------------------------------------------------------------ #


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """A freshly seeded database for each test."""
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    db.seed_db()


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setitem(flask_app.config, "TESTING", True)
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


def log_in(client, email, password):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302, f"Login failed for {email}"


@pytest.fixture
def auth_client(client):
    """A client signed in as the seeded demo user."""
    log_in(client, DEMO_EMAIL, DEMO_PASSWORD)
    return client


@pytest.fixture
def other_client(app):
    """A second signed-in user who owns no expenses."""
    db.create_user("Other", OTHER_EMAIL, OTHER_PASSWORD)
    other = app.test_client()
    log_in(other, OTHER_EMAIL, OTHER_PASSWORD)
    return other


def execute(sql, params=()):
    conn = db.get_db()
    try:
        rows = [dict(row) for row in conn.execute(sql, params)]
        conn.commit()
        return rows
    finally:
        conn.close()


def all_expenses():
    return execute("SELECT * FROM expenses ORDER BY id")


def expense(description):
    """The single expense with this description."""
    rows = execute("SELECT * FROM expenses WHERE description = ?", (description,))
    assert len(rows) == 1, f"Expected one expense described {description!r}"
    return rows[0]


def expense_by_id(expense_id):
    rows = execute("SELECT * FROM expenses WHERE id = ?", (expense_id,))
    assert len(rows) == 1, f"Expected expense {expense_id} to exist"
    return rows[0]


def demo_id():
    return db.get_user_by_email(DEMO_EMAIL)["id"]


def edit_url(expense_id):
    return f"/expenses/{expense_id}/edit"


def day(number):
    """A day of the current month, as the seed data is dated."""
    return date.today().replace(day=number).isoformat()


def form_data(**overrides):
    """A valid submission that differs from every seeded expense."""
    data = {
        "amount": "100.50",
        "category": "Food",
        "date": "2025-06-15",
        "description": "Lunch",
    }
    data.update(overrides)
    return data


def current_data(row, **overrides):
    """The values a pre-filled form would submit for a saved expense."""
    data = {
        "amount": f"{row['amount']:.2f}",
        "category": row["category"],
        "date": row["date"],
        "description": row["description"] or "",
    }
    data.update(overrides)
    return data


def assert_redirects_to_login(response):
    assert response.status_code == 302, f"Expected 302, got {response.status_code}"
    assert (
        urlsplit(response.headers["Location"]).path == "/login"
    ), "Expected a redirect to /login"


def assert_redirects_to_updated(response):
    assert response.status_code in (
        302,
        303,
    ), f"Expected a redirect, got {response.status_code}"
    target = urlsplit(response.headers["Location"])
    assert target.path == "/profile", "Expected a redirect to the profile page"
    assert parse_qs(target.query) == {"updated": ["1"]}, "Expected ?updated=1"


def save(client, target, /, **changes):
    """Edit a seeded expense and return its row as stored afterwards."""
    row = expense(target)
    response = client.post(edit_url(row["id"]), data=current_data(row, **changes))
    assert_redirects_to_updated(response)
    return expense_by_id(row["id"])


def profile_context(app, client, url="/profile"):
    """Fetch a profile page and return (page, template context)."""
    contexts = []

    def record(sender, template, context, **extra):
        contexts.append(context)

    with template_rendered.connected_to(record, app):
        page = Page(client.get(url))
    assert page.status == 200, f"Expected 200 for {url}, got {page.status}"
    return page, contexts[-1]


def assert_rejected(client, data, message):
    """Submit invalid data: 200, the message is shown and nothing changes."""
    before = all_expenses()
    url = edit_url(expense(BILL)["id"])
    page = Page(client.post(url, data=data))
    assert page.status == 200, f"Expected 200, got {page.status}"
    assert message in page.text, f"Expected the message {message!r}"
    assert all_expenses() == before, "Invalid input must not change the database"
    return page


def assert_values_kept(page, data):
    """The re-rendered form shows what was typed, not what is saved."""
    for name in ("amount", "date", "description"):
        if name in data:
            assert page.value(name) == data[name], f"{name} was not kept"
    category = data.get("category", "").strip()
    if category in CATEGORIES:
        assert page.selected_category == category, "category was not kept"
    else:
        assert (
            page.selected_category is None
        ), "The saved category must not replace what was submitted"


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #


class TestAuthGuard:
    def test_get_signed_out_redirects_to_login(self, client):
        assert_redirects_to_login(client.get(edit_url(expense(BILL)["id"])))

    @pytest.mark.parametrize(
        "data",
        [
            form_data(),
            form_data(amount="nan"),
            {},
        ],
        ids=["valid", "invalid", "empty"],
    )
    def test_post_signed_out_redirects_and_changes_nothing(self, client, data):
        url = edit_url(expense(BILL)["id"])
        before = all_expenses()
        assert_redirects_to_login(client.post(url, data=data))
        assert all_expenses() == before, "A signed-out POST must change nothing"

    def test_post_after_logout_redirects_and_changes_nothing(self, auth_client):
        url = edit_url(expense(BILL)["id"])
        auth_client.get("/logout")
        before = all_expenses()
        assert_redirects_to_login(auth_client.post(url, data=form_data()))
        assert all_expenses() == before

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_session_user_missing_clears_session_and_redirects(self, client, method):
        url = edit_url(expense(BILL)["id"])
        with client.session_transaction() as session:
            session["user_id"] = 999999
        before = all_expenses()
        kwargs = {"data": form_data()} if method == "post" else {}

        assert_redirects_to_login(getattr(client, method)(url, **kwargs))

        with client.session_transaction() as session:
            assert "user_id" not in session, "The stale session must be cleared"
        assert all_expenses() == before


# ------------------------------------------------------------------ #
# Missing and foreign expenses                                        #
# ------------------------------------------------------------------ #


class TestNotFound:
    @pytest.mark.parametrize("expense_id", MISSING_IDS)
    def test_get_missing_expense_returns_404(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        assert response.status_code == 404

    @pytest.mark.parametrize("expense_id", MISSING_IDS)
    @pytest.mark.parametrize(
        "data",
        [
            form_data(),
            form_data(amount="0"),
        ],
        ids=["valid", "invalid"],
    )
    def test_post_missing_expense_returns_404(self, auth_client, expense_id, data):
        before = all_expenses()
        response = auth_client.post(edit_url(expense_id), data=data)
        assert response.status_code == 404
        assert all_expenses() == before, "A 404 must not create or change rows"

    def test_get_other_users_expense_returns_404(self, other_client):
        response = other_client.get(edit_url(expense(BILL)["id"]))
        assert response.status_code == 404
        assert BILL not in response.get_data(
            as_text=True
        ), "Another user's expense must not leak"

    @pytest.mark.parametrize(
        "data",
        [
            form_data(),
            form_data(amount="0"),
            form_data(category="Travel"),
            form_data(date="tomorrow"),
            form_data(description="a" * 201),
            {},
        ],
        ids=[
            "valid",
            "bad-amount",
            "bad-category",
            "bad-date",
            "long-description",
            "empty",
        ],
    )
    def test_post_other_users_expense_returns_404_and_changes_nothing(
        self, other_client, data
    ):
        url = edit_url(expense(BILL)["id"])
        before = all_expenses()
        response = other_client.post(url, data=data)
        assert (
            response.status_code == 404
        ), "Ownership must be checked before the input is validated"
        assert all_expenses() == before

    def test_owners_user_id_in_form_does_not_grant_access(self, other_client):
        url = edit_url(expense(BILL)["id"])
        before = all_expenses()
        response = other_client.post(url, data=form_data(user_id=str(demo_id())))
        assert response.status_code == 404
        assert all_expenses() == before

    def test_user_id_in_form_is_ignored_when_saving(self, auth_client):
        other = db.create_user("Other", OTHER_EMAIL, OTHER_PASSWORD)
        row = save(auth_client, BILL, amount="150", user_id=str(other))
        assert row["user_id"] == demo_id(), "user_id must come from the session"
        assert row["amount"] == 150


# ------------------------------------------------------------------ #
# Edit links on the profile page                                      #
# ------------------------------------------------------------------ #


class TestEditLinks:
    def test_every_unfiltered_transaction_has_its_own_edit_link(self, auth_client):
        page = Page(auth_client.get("/profile"))
        expected = [edit_url(expense(d)["id"]) for d in SEEDED_NEWEST_FIRST]
        assert page.edit_hrefs == expected, "One Edit link per row, in row order"
        for description in SEEDED_NEWEST_FIRST:
            assert page.row(description).endswith(
                "Edit"
            ), f"No Edit link in the row for {description!r}"

    def test_date_filtered_transactions_have_edit_links(self, auth_client):
        page = Page(auth_client.get(f"/profile?from={day(1)}&to={day(3)}"))
        expected = [edit_url(expense(d)["id"]) for d in SEEDED_NEWEST_FIRST[-3:]]
        assert page.edit_hrefs == expected

    def test_filtered_rows_older_than_ten_newest_have_edit_links(self, auth_client):
        old = [
            db.create_expense(demo_id(), 1.0, "Other", "2000-01-01", f"Old {n}")
            for n in range(12)
        ]
        page = Page(auth_client.get("/profile?from=2000-01-01&to=2000-01-31"))
        assert page.edit_hrefs == [edit_url(i) for i in reversed(old)]

    def test_empty_table_row_spans_five_columns(self, auth_client):
        page = Page(auth_client.get("/profile?from=1990-01-01&to=1990-01-31"))
        spans = [a.get("colspan") for t, a in page.tags if t == "td"]
        assert spans == ["5"], "The empty row must span all five columns"
        assert page.edit_hrefs == []


# ------------------------------------------------------------------ #
# The form                                                            #
# ------------------------------------------------------------------ #


class TestForm:
    @pytest.mark.parametrize("description", SEEDED_NEWEST_FIRST)
    def test_edit_link_opens_form_with_saved_values(self, auth_client, description):
        row = expense(description)
        hrefs = Page(auth_client.get("/profile")).edit_hrefs
        assert edit_url(row["id"]) in hrefs

        page = Page(auth_client.get(edit_url(row["id"])))

        assert page.status == 200
        assert page.value("amount") == f"{row['amount']:.2f}"
        assert page.selected_category == row["category"]
        assert page.value("date") == row["date"]
        assert page.value("description") == description

    @pytest.mark.parametrize(
        "description, shown",
        [
            (BILL, "120.00"),
            ("Groceries at local market", "45.50"),
        ],
    )
    def test_amount_is_filled_with_two_decimal_places(
        self, auth_client, description, shown
    ):
        url = edit_url(expense(description)["id"])
        assert Page(auth_client.get(url)).value("amount") == shown

    def test_null_description_gives_an_empty_field(self, auth_client):
        new_id = db.create_expense(demo_id(), 9.0, "Other", day(9), None)
        page = Page(auth_client.get(edit_url(new_id)))
        assert page.status == 200
        assert page.value("description") == ""
        assert "None" not in page.html

    def test_saved_description_is_html_escaped(self, auth_client):
        payload = '"><script>alert(1)</script>'
        new_id = db.create_expense(demo_id(), 9.0, "Other", day(9), payload)
        page = Page(auth_client.get(edit_url(new_id)))
        assert "<script>alert(1)</script>" not in page.html
        assert page.value("description") == payload

    def test_form_is_titled_and_posts_to_this_expense(self, auth_client):
        url = edit_url(expense(BILL)["id"])
        page = Page(auth_client.get(url))
        assert re.search(r"<title>[^<]*Edit expense", page.html)
        assert "Edit expense" in page.text
        forms = [a for t, a in page.tags if t == "form"]
        assert any(
            f.get("method", "").lower() == "post" and f.get("action") == url
            for f in forms
        ), f"Expected a POST form targeting {url}"
        buttons = [b for b in page.buttons if page.words(b) == "Save changes"]
        assert buttons, "Expected a 'Save changes' button"
        assert buttons[0]["attrs"].get("type", "submit") == "submit"

    def test_untouched_form_shows_no_error_and_changes_nothing(self, auth_client):
        before = all_expenses()
        page = Page(auth_client.get(edit_url(expense(BILL)["id"])))
        assert not any("auth-error" in a.get("class", "") for _, a in page.tags)
        assert all_expenses() == before

    def test_form_has_no_user_id_field(self, auth_client):
        page = Page(auth_client.get(edit_url(expense(BILL)["id"])))
        assert not any(a.get("name") == "user_id" for _, a in page.tags)

    def test_form_lists_exactly_the_seven_categories(self, auth_client):
        page = Page(auth_client.get(edit_url(expense(BILL)["id"])))
        assert sorted(page.category_values) == sorted(CATEGORIES)

    def test_cancel_returns_to_profile_without_saving(self, auth_client):
        before = all_expenses()
        page = Page(auth_client.get(edit_url(expense(BILL)["id"])))
        href = page.link("Cancel")
        assert href == "/profile"
        profile = Page(auth_client.get(href))
        assert profile.status == 200
        assert UPDATED_MSG not in profile.text
        assert all_expenses() == before


# ------------------------------------------------------------------ #
# Saving                                                              #
# ------------------------------------------------------------------ #


class TestSaving:
    def test_changing_bill_updates_message_count_and_total(self, app, auth_client):
        bill = expense(BILL)
        response = auth_client.post(
            edit_url(bill["id"]), data=current_data(bill, amount="150.00")
        )
        assert_redirects_to_updated(response)

        page, context = profile_context(app, auth_client, response.headers["Location"])

        assert UPDATED_MSG in page.text
        assert context["stats"]["transaction_count"] == 8
        assert "रू376.24" in page.text
        assert "रू150.00" in page.row(BILL)
        assert "$" not in page.text

    def test_update_keeps_id_owner_and_created_at(self, auth_client):
        execute(
            "UPDATE expenses SET created_at = ? WHERE description = ?",
            ("2000-01-02 03:04:05", BILL),
        )
        before = expense(BILL)
        others = [r for r in all_expenses() if r["id"] != before["id"]]

        row = save(auth_client, BILL, amount="150.00")

        assert row == {
            **before,
            "amount": 150.0,
        }, "Only the amount should change; id, user_id and created_at stay"
        assert [r for r in all_expenses() if r["id"] != before["id"]] == others
        assert len(all_expenses()) == 8, "Editing must not add a row"

    def test_all_fields_can_be_changed(self, auth_client):
        row = expense(BILL)
        data = form_data()
        assert_redirects_to_updated(auth_client.post(edit_url(row["id"]), data=data))
        stored = expense_by_id(row["id"])
        assert (
            stored["amount"],
            stored["category"],
            stored["date"],
            stored["description"],
        ) == (100.5, "Food", "2025-06-15", "Lunch")

    def test_saving_unchanged_values_succeeds(self, auth_client):
        before = all_expenses()
        save(auth_client, BILL)
        assert all_expenses() == before

    def test_category_change_is_reflected_in_breakdown(self, app, auth_client):
        save(auth_client, BILL, category="Transport")

        page, context = profile_context(app, auth_client)

        amounts = {c["name"]: c["amount"] for c in context["categories"]}
        assert "Bills" not in amounts, "No Bills spending should remain"
        assert amounts["Transport"] == "रू140.00"
        assert context["stats"]["top_category"] == "Transport"
        assert "Transport" in page.row(BILL)

    def test_date_change_reorders_transactions(self, auth_client):
        row = save(auth_client, "Groceries at local market", date=day(28))
        page = Page(auth_client.get("/profile"))
        assert page.edit_hrefs[0] == edit_url(
            row["id"]
        ), "The newest date should be listed first"
        assert len(page.edit_hrefs) == 8

    def test_date_change_is_reflected_in_date_filter(self, auth_client):
        row = save(auth_client, BILL, date="2000-01-15")

        old = Page(auth_client.get("/profile?from=2000-01-01&to=2000-01-31"))
        current = Page(auth_client.get(f"/profile?from={day(1)}&to={day(28)}"))

        assert old.edit_hrefs == [edit_url(row["id"])]
        assert "रू120.00" in old.text
        assert BILL not in current.text
        assert "रू226.24" in current.text, "The total should drop by रू120.00"

    @pytest.mark.parametrize("description", ["", "     "], ids=["empty", "spaces"])
    def test_clearing_description_saves_null_and_shows_dash(
        self, auth_client, description
    ):
        row = save(auth_client, BILL, description=description)
        assert row["description"] is None
        page = Page(auth_client.get("/profile"))
        assert "—" in page.row("रू120.00")

    def test_sql_in_description_is_stored_literally(self, auth_client):
        text = "x', amount = 0 WHERE 1=1; --"
        others = [r for r in all_expenses() if r["description"] != BILL]
        row = save(auth_client, BILL, description=text)
        assert (row["description"], row["amount"]) == (text, 120.0)
        assert [r for r in all_expenses() if r["id"] != row["id"]] == others

    @pytest.mark.parametrize("amount", ["0.01", ".5", "10000000"])
    def test_amount_within_limits_is_saved(self, auth_client, amount):
        row = save(auth_client, BILL, amount=amount)
        assert row["amount"] == pytest.approx(float(amount))

    def test_description_of_200_characters_is_saved(self, auth_client):
        row = save(auth_client, BILL, description="a" * 200)
        assert row["description"] == "a" * 200


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #


class TestValidation:
    @pytest.mark.parametrize("field", ["amount", "category", "date"])
    @pytest.mark.parametrize("how", ["empty", "spaces", "absent"])
    def test_missing_required_field_is_rejected(self, auth_client, field, how):
        data = form_data()
        if how == "absent":
            del data[field]
        else:
            data[field] = "" if how == "empty" else "  "
        page = assert_rejected(auth_client, data, REQUIRED_MSG)
        assert_values_kept(page, data)

    def test_completely_empty_post_is_rejected(self, auth_client):
        assert_rejected(auth_client, {}, REQUIRED_MSG)

    @pytest.mark.parametrize(
        "amount",
        [
            "0",
            "0.00",
            "-1",
            "-0.01",
            "10000000.01",
            "10000001",
            "9" * 400,
            "1.234",
            "0.001",
            "5.",
            ".",
            ".123",
            "١٢",
            "１２",
            "abc",
            "12abc",
            "nan",
            "NaN",
            "inf",
            "-inf",
            "Infinity",
            "1e9",
            "1e3",
            "0x10",
            "+5",
            "1,000",
            "रू100",
            "1_000",
        ],
    )
    def test_invalid_amount_is_rejected(self, auth_client, amount):
        data = form_data(amount=amount)
        page = assert_rejected(auth_client, data, AMOUNT_MSG)
        assert_values_kept(page, data)

    @pytest.mark.parametrize(
        "category",
        [
            "Travel",
            "food",
            "FOOD",
            "Food,Bills",
            "Food' OR '1'='1",
        ],
    )
    def test_unknown_category_is_rejected(self, auth_client, category):
        data = form_data(category=category)
        page = assert_rejected(auth_client, data, CATEGORY_MSG)
        assert_values_kept(page, data)

    @pytest.mark.parametrize(
        "bad_date",
        [
            "2026-02-30",
            "2025-02-29",
            "2026-13-01",
            "2026-00-10",
            "31-12-2026",
            "31/12/2026",
            "2026/01/15",
            "tomorrow",
        ],
    )
    def test_invalid_date_is_rejected(self, auth_client, bad_date):
        data = form_data(date=bad_date)
        page = assert_rejected(auth_client, data, DATE_MSG)
        assert_values_kept(page, data)

    def test_description_over_200_characters_is_rejected(self, auth_client):
        data = form_data(description="a" * 201)
        page = assert_rejected(auth_client, data, DESCRIPTION_MSG)
        assert_values_kept(page, data)

    def test_rejected_form_still_posts_to_this_expense(self, auth_client):
        url = edit_url(expense(BILL)["id"])
        page = assert_rejected(auth_client, form_data(amount="0"), AMOUNT_MSG)
        assert any(t == "form" and a.get("action") == url for t, a in page.tags)

    def test_edit_route_reuses_parse_expense_form(self, auth_client, monkeypatch):
        monkeypatch.setattr(
            sys.modules[flask_app.import_name],
            "parse_expense_form",
            lambda form: (None, "Shared validator was used."),
        )
        assert_rejected(auth_client, form_data(), "Shared validator was used.")


# ------------------------------------------------------------------ #
# Profile message and adding                                          #
# ------------------------------------------------------------------ #


class TestProfileMessage:
    @pytest.mark.parametrize(
        "url",
        [
            "/profile",
            "/profile?updated=0",
            "/profile?updated=",
            "/profile?added=1",
        ],
    )
    def test_no_updated_message_without_updated_flag(self, auth_client, url):
        page = Page(auth_client.get(url))
        assert page.status == 200
        assert UPDATED_MSG not in page.text

    def test_updated_flag_shows_message(self, auth_client):
        page = Page(auth_client.get("/profile?updated=1"))
        assert UPDATED_MSG in page.text
        assert ADDED_MSG not in page.text


class TestAddStillWorks:
    def test_adding_an_expense_saves_it_and_gives_it_an_edit_link(self, auth_client):
        response = auth_client.post(ADD_URL, data=form_data(date=day(9)))
        assert response.status_code in (302, 303)
        target = urlsplit(response.headers["Location"])
        assert (target.path, parse_qs(target.query)) == (
            "/profile",
            {"added": ["1"]},
        )
        assert len(all_expenses()) == 9
        row = expense("Lunch")
        page = Page(auth_client.get(response.headers["Location"]))
        assert ADDED_MSG in page.text
        assert edit_url(row["id"]) in page.edit_hrefs

    def test_add_and_edit_forms_share_the_same_fields(self, auth_client):
        add = Page(auth_client.get(ADD_URL))
        edit = Page(auth_client.get(edit_url(expense(BILL)["id"])))
        for name in ("amount", "category", "date", "description"):
            add_tag, add_attrs = add.field(name)
            edit_tag, edit_attrs = edit.field(name)
            add_attrs.pop("value", None)
            edit_attrs.pop("value", None)
            assert (add_tag, add_attrs) == (
                edit_tag,
                edit_attrs,
            ), f"The {name} field differs between add and edit"


# ------------------------------------------------------------------ #
# Data helpers                                                        #
# ------------------------------------------------------------------ #


class TestDataHelpers:
    def test_update_expense_with_owner_returns_true(self):
        row = expense(BILL)
        assert (
            db.update_expense(row["id"], demo_id(), 150.0, "Other", "2026-01-15", None)
            is True
        )
        assert expense_by_id(row["id"]) == {
            **row,
            "amount": 150.0,
            "category": "Other",
            "date": "2026-01-15",
            "description": None,
        }

    def test_update_expense_with_wrong_user_returns_false(self):
        other = db.create_user("Other", OTHER_EMAIL, OTHER_PASSWORD)
        before = all_expenses()
        assert (
            db.update_expense(
                expense(BILL)["id"], other, 1.0, "Other", "2026-01-15", "Hijacked"
            )
            is False
        )
        assert all_expenses() == before

    def test_update_expense_with_missing_id_returns_false(self):
        before = all_expenses()
        assert (
            db.update_expense(99999, demo_id(), 1.0, "Other", "2026-01-15", None)
            is False
        )
        assert all_expenses() == before

    def test_get_expense_returns_the_owners_expense(self):
        row = expense(BILL)
        found = queries.get_expense(row["id"], demo_id())
        assert found is not None
        for key in ("id", "amount", "category", "date", "description"):
            assert found[key] == row[key], f"Wrong {key}"

    def test_get_expense_with_wrong_user_returns_none(self):
        other = db.create_user("Other", OTHER_EMAIL, OTHER_PASSWORD)
        assert queries.get_expense(expense(BILL)["id"], other) is None

    def test_recent_transactions_include_ids(self):
        rows = queries.get_recent_transactions(demo_id())
        assert [r["id"] for r in rows] == [
            expense(d)["id"] for d in SEEDED_NEWEST_FIRST
        ]


# ------------------------------------------------------------------ #
# Implementation rules                                                #
# ------------------------------------------------------------------ #


class TestRules:
    def test_route_contains_no_database_logic(self):
        source = inspect.getsource(flask_app.view_functions["edit_expense"])
        assert not re.search(
            r"get_db|\.execute\(|\bSELECT\b|\bUPDATE\b", source
        ), "DB logic belongs in database/, not in the route"

    def test_no_orm_is_used(self):
        for path in [ROOT / "app.py", *(ROOT / "database").glob("*.py")]:
            source = path.read_text(encoding="utf-8").lower()
            assert "sqlalchemy" not in source, f"ORM used in {path.name}"

    def test_password_is_still_hashed(self):
        stored = db.get_user_by_email(DEMO_EMAIL)["password_hash"]
        assert DEMO_PASSWORD not in stored

    @pytest.mark.parametrize(
        "name",
        [
            "edit_expense.html",
            "add_expense.html",
            "profile.html",
        ],
    )
    def test_page_templates_extend_base(self, name):
        source = (ROOT / "templates" / name).read_text(encoding="utf-8")
        assert re.search(r"{%-?\s*extends\s+[\"']base\.html[\"']", source)

    def test_fields_partial_is_included_by_both_forms(self):
        templates = ROOT / "templates"
        partial = (templates / "_expense_fields.html").read_text(encoding="utf-8")
        assert not re.search(r"{%-?\s*extends\b", partial), "The partial is not a page"
        for name in ("add_expense.html", "edit_expense.html"):
            source = (templates / name).read_text(encoding="utf-8")
            assert re.search(
                r"{%-?\s*include\s+[\"']_expense_fields\.html[\"']", source
            ), f"{name} should include the shared fields"

    @pytest.mark.parametrize("page_name", ["edit", "profile"])
    def test_page_has_no_inline_styles_or_javascript(self, auth_client, page_name):
        url = edit_url(expense(BILL)["id"]) if page_name == "edit" else "/profile"
        page = Page(auth_client.get(url))
        for tag, attrs in page.tags:
            assert tag != "style", "No <style> blocks allowed"
            assert "style" not in attrs, f"Inline style on <{tag}>"
            assert not any(
                a.startswith("on") for a in attrs
            ), f"Inline JavaScript handler on <{tag}>"
            if tag == "script":
                assert attrs.get("src"), "Inline <script> is not allowed"

    def test_profile_css_uses_variables_not_hex_colours(self):
        css = (ROOT / "static" / "css" / "profile.css").read_text(encoding="utf-8")
        assert not re.search(r":[^;{}]*#[0-9a-fA-F]{3,8}\b", css)

    def test_edit_link_is_styled_and_placed_at_mobile_width(self, auth_client):
        """A stand-in only: real mobile usability needs a manual check."""
        css = (ROOT / "static" / "css" / "profile.css").read_text(encoding="utf-8")
        assert ".profile-edit" in css, "The Edit link should be styled"
        narrow = css.split("@media (max-width: 600px)", 1)
        assert len(narrow) == 2, "Expected the narrow-width layout"
        assert re.search(
            r"grid-area:\s*actions", narrow[1]
        ), "The actions cell needs a place in the stacked row"
        url = edit_url(expense(BILL)["id"])
        assert 'name="viewport"' in Page(auth_client.get(url)).html

    def test_delete_route_is_not_implemented(self, auth_client):
        before = all_expenses()
        auth_client.get(f"/expenses/{expense(BILL)['id']}/delete")
        assert all_expenses() == before, "Delete belongs to Step 9"
