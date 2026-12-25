"""Spec tests for Step 7: Add Expense (.claude/specs/07-add-expense.md).

Every test runs against its own temporary database. database.db.DB_PATH is
patched before `app` is imported, because importing it creates and seeds the
database, and the real expense_tracker.db must never be touched.
"""

import sqlite3
import sys
import tempfile
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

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


ADD_URL = "/expenses/add"
DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
CATEGORIES = [
    "Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other",
]

REQUIRED_MSG = "Amount, category and date are required."
AMOUNT_MSG = (
    "Enter an amount between रू0.01 and रू1,00,00,000, "
    "with at most 2 decimal places."
)
CATEGORY_MSG = "Choose a category from the list."
DATE_MSG = "Enter a valid date."
DESCRIPTION_MSG = "Description must be 200 characters or fewer."
ADDED_MSG = "Expense added."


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
        self.tags = []      # (tag, attrs) for every start tag
        self.links = []     # {"attrs", "parts"}
        self.labels = []
        self.buttons = []
        self.options = []
        self.rows = []      # one record per <tr>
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
            "a": self.links, "label": self.labels, "button": self.buttons,
            "option": self.options, "tr": self.rows,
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
            (tag, attrs) for tag, attrs in self.tags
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


def expense_data(**overrides):
    data = {
        "amount": "100.50",
        "category": "Food",
        "date": date.today().isoformat(),
        "description": "Lunch",
    }
    data.update(overrides)
    return data


def all_expenses():
    conn = db.get_db()
    try:
        return [
            dict(row)
            for row in conn.execute("SELECT * FROM expenses ORDER BY id")
        ]
    finally:
        conn.close()


def demo_id():
    return db.get_user_by_email(DEMO_EMAIL)["id"]


def assert_redirects_to_login(response):
    assert response.status_code == 302, f"Expected 302, got {response.status_code}"
    assert urlsplit(response.headers["Location"]).path == "/login", (
        "Expected a redirect to /login"
    )


def assert_saved(client, **overrides):
    """Submit a valid expense and return the single new row."""
    before = all_expenses()
    response = client.post(ADD_URL, data=expense_data(**overrides))
    assert response.status_code in (302, 303), (
        f"Expected a redirect, got {response.status_code}"
    )
    after = all_expenses()
    assert len(after) == len(before) + 1, "Expected exactly one new expense"
    return after[-1]


def assert_rejected(client, data, message):
    """Submit invalid data: 200, the message is shown and nothing is saved."""
    before = all_expenses()
    page = Page(client.post(ADD_URL, data=data))
    assert page.status == 200, f"Expected 200, got {page.status}"
    assert message in page.text, f"Expected the message {message!r}"
    assert all_expenses() == before, "Invalid input must not change the database"
    return page


def assert_values_kept(page, data):
    for name in ("amount", "date", "description"):
        if name in data:
            assert page.value(name) == data[name], f"{name} was not kept"
    if data.get("category") in CATEGORIES:
        assert page.selected_category == data["category"], "category was not kept"


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_get_form_signed_out_redirects_to_login(self, client):
        assert_redirects_to_login(client.get(ADD_URL))

    @pytest.mark.parametrize("data", [
        expense_data(),
        expense_data(amount="nan"),
        {},
    ], ids=["valid", "invalid", "empty"])
    def test_post_signed_out_redirects_and_saves_nothing(self, client, data):
        before = all_expenses()
        assert_redirects_to_login(client.post(ADD_URL, data=data))
        assert all_expenses() == before, "A signed-out POST must save nothing"

    def test_post_after_logout_redirects_and_saves_nothing(self, auth_client):
        auth_client.get("/logout")
        before = all_expenses()
        assert_redirects_to_login(auth_client.post(ADD_URL, data=expense_data()))
        assert all_expenses() == before

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_session_user_missing_clears_session_and_redirects(self, client, method):
        with client.session_transaction() as session:
            session["user_id"] = 999999
        before = all_expenses()
        kwargs = {"data": expense_data()} if method == "post" else {}

        assert_redirects_to_login(getattr(client, method)(ADD_URL, **kwargs))

        with client.session_transaction() as session:
            assert "user_id" not in session, "The stale session must be cleared"
        assert all_expenses() == before

    def test_session_cookie_samesite_is_lax(self, app):
        assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


# ------------------------------------------------------------------ #
# The form                                                            #
# ------------------------------------------------------------------ #

class TestForm:
    def test_get_form_signed_in_returns_200_with_no_message(self, auth_client):
        before = all_expenses()
        page = Page(auth_client.get(ADD_URL))
        assert page.status == 200
        assert not any("auth-error" in a.get("class", "") for _, a in page.tags), (
            "An untouched form must not show an error"
        )
        assert all_expenses() == before, "GET must not save anything"

    def test_form_posts_to_add_expense(self, auth_client):
        page = Page(auth_client.get(ADD_URL))
        forms = [attrs for tag, attrs in page.tags if tag == "form"]
        assert any(
            f.get("method", "").lower() == "post" and f.get("action") == ADD_URL
            for f in forms
        ), "Expected a POST form targeting /expenses/add"

    def test_form_date_defaults_to_today(self, auth_client):
        first = date.today().isoformat()
        page = Page(auth_client.get(ADD_URL))
        last = date.today().isoformat()
        assert page.field("date")[1].get("type") == "date"
        assert page.value("date") in (first, last), "Date should be today"

    def test_form_lists_exactly_the_seven_categories(self, auth_client):
        page = Page(auth_client.get(ADD_URL))
        assert page.field("category")[0] == "select"
        assert sorted(page.category_values) == sorted(CATEGORIES)

    def test_categories_constant_matches_spec(self):
        assert sorted(db.CATEGORIES) == sorted(CATEGORIES)

    def test_form_amount_field_attributes(self, auth_client):
        tag, attrs = Page(auth_client.get(ADD_URL)).field("amount")
        assert tag == "input"
        assert attrs.get("type") == "number"
        assert attrs.get("step") == "0.01"
        assert attrs.get("min") == "0.01"

    def test_form_amount_is_labelled_in_rupees(self, auth_client):
        page = Page(auth_client.get(ADD_URL))
        assert any("रू" in page.words(label) for label in page.labels)
        assert "$" not in page.text, "Amounts must never be shown in dollars"

    def test_form_description_is_optional_and_limited(self, auth_client):
        page = Page(auth_client.get(ADD_URL))
        tag, attrs = page.field("description")
        assert tag == "input"
        assert attrs.get("type", "text") == "text"
        assert attrs.get("maxlength") == "200"
        hints = [page.words(label) for label in page.labels]
        hints.append(attrs.get("placeholder", ""))
        assert any("optional" in hint.lower() for hint in hints), (
            "Description should be marked optional"
        )

    def test_form_has_add_expense_submit_button(self, auth_client):
        page = Page(auth_client.get(ADD_URL))
        buttons = [b for b in page.buttons if page.words(b) == "Add expense"]
        assert buttons, "Expected an 'Add expense' button"
        assert buttons[0]["attrs"].get("type", "submit") == "submit"

    def test_cancel_link_returns_to_profile_without_saving(self, auth_client):
        before = all_expenses()
        href = Page(auth_client.get(ADD_URL)).link("Cancel")
        assert href == "/profile"
        assert auth_client.get(href).status_code == 200
        assert all_expenses() == before

    def test_form_uses_base_layout_and_shared_classes(self, auth_client):
        page = Page(auth_client.get(ADD_URL))
        assert "css/style.css" in page.html, "Expected the base.html stylesheet"
        classes = {
            name for _, attrs in page.tags
            for name in attrs.get("class", "").split()
        }
        expected = {
            "auth-section", "auth-card", "form-group", "form-input", "btn-submit",
        }
        assert expected <= classes, f"Missing classes: {expected - classes}"

    def test_form_has_no_inline_styles_or_handlers(self, auth_client):
        page = Page(auth_client.get(ADD_URL))
        for tag, attrs in page.tags:
            assert tag != "style", "No <style> blocks allowed"
            assert "style" not in attrs, f"Inline style on <{tag}>"
            assert not any(a.startswith("on") for a in attrs), (
                f"Inline JavaScript handler on <{tag}>"
            )


# ------------------------------------------------------------------ #
# Saving                                                              #
# ------------------------------------------------------------------ #

class TestSaving:
    def test_valid_post_redirects_to_profile_added(self, auth_client):
        response = auth_client.post(ADD_URL, data=expense_data())
        assert response.status_code in (302, 303)
        target = urlsplit(response.headers["Location"])
        assert target.path == "/profile"
        assert parse_qs(target.query) == {"added": ["1"]}

    def test_valid_post_stores_all_fields(self, auth_client):
        row = assert_saved(auth_client)
        assert row["user_id"] == demo_id()
        assert row["amount"] == pytest.approx(100.50)
        assert row["category"] == "Food"
        assert row["date"] == date.today().isoformat()
        assert row["description"] == "Lunch"
        assert row["created_at"], "created_at should be filled in"

    @pytest.mark.parametrize("amount", [
        "0.01", ".5", ".05", "1", "100.5", "100.50", "10000000", "10000000.00",
    ])
    def test_amount_within_limits_is_saved(self, auth_client, amount):
        row = assert_saved(auth_client, amount=amount)
        assert row["amount"] == pytest.approx(float(amount))

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_each_category_is_accepted(self, auth_client, category):
        assert assert_saved(auth_client, category=category)["category"] == category

    @pytest.mark.parametrize("day", ["2000-01-01", "2024-02-29", "2099-12-31"])
    def test_past_leap_and_future_dates_are_saved(self, auth_client, day):
        assert assert_saved(auth_client, date=day)["date"] == day

    @pytest.mark.parametrize("description", ["", "     "], ids=["empty", "spaces"])
    def test_blank_description_is_stored_as_null(self, auth_client, description):
        row = assert_saved(auth_client, description=description)
        assert row["description"] is None

    def test_omitted_description_is_stored_as_null(self, auth_client):
        data = expense_data()
        del data["description"]
        response = auth_client.post(ADD_URL, data=data)
        assert response.status_code in (302, 303)
        assert all_expenses()[-1]["description"] is None

    def test_description_is_trimmed(self, auth_client):
        row = assert_saved(auth_client, description="  Team lunch  ")
        assert row["description"] == "Team lunch"

    @pytest.mark.parametrize("description", [
        "a" * 200,
        "  " + "a" * 200 + "  ",
        "रू" * 100,
    ], ids=["exactly-200", "200-after-trim", "200-non-ascii"])
    def test_description_up_to_200_characters_is_saved(self, auth_client, description):
        row = assert_saved(auth_client, description=description)
        assert row["description"] == description.strip()

    def test_amount_and_category_are_trimmed(self, auth_client):
        row = assert_saved(auth_client, amount=" 12.5 ", category=" Bills ")
        assert (row["amount"], row["category"]) == (12.5, "Bills")

    def test_sql_in_description_is_stored_literally(self, auth_client):
        text = "x'); DROP TABLE expenses; --"
        assert assert_saved(auth_client, description=text)["description"] == text
        assert len(all_expenses()) == 9

    def test_user_id_in_form_is_ignored(self, auth_client):
        other = db.create_user("Other", "other@spendly.com", "password123")
        row = assert_saved(auth_client, user_id=str(other))
        assert row["user_id"] == demo_id(), "user_id must come from the session"


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

class TestValidation:
    @pytest.mark.parametrize("field", ["amount", "category", "date"])
    @pytest.mark.parametrize("how", ["empty", "spaces", "absent"])
    def test_missing_required_field_is_rejected(self, auth_client, field, how):
        data = expense_data()
        if how != "absent":
            data[field] = "" if how == "empty" else "  "
        else:
            del data[field]
        page = assert_rejected(auth_client, data, REQUIRED_MSG)
        assert_values_kept(page, data)

    def test_completely_empty_post_is_rejected(self, auth_client):
        assert_rejected(auth_client, {}, REQUIRED_MSG)

    @pytest.mark.parametrize("amount", [
        "0", "0.00", "-1", "-0.01", "10000000.01", "10000001", "9" * 400,
        "1.234", "0.001", "5.", ".", ".123", "١٢", "１２", "abc", "12abc", "nan", "NaN", "inf", "-inf",
        "Infinity", "1e9", "1e3", "0x10", "+5", "1,000", "रू100", "1_000",
    ])
    def test_invalid_amount_is_rejected(self, auth_client, amount):
        data = expense_data(amount=amount)
        page = assert_rejected(auth_client, data, AMOUNT_MSG)
        assert_values_kept(page, data)

    @pytest.mark.parametrize("category", [
        "Travel", "food", "FOOD", "Food,Bills", "Food' OR '1'='1",
    ])
    def test_unknown_category_is_rejected(self, auth_client, category):
        data = expense_data(category=category)
        page = assert_rejected(auth_client, data, CATEGORY_MSG)
        assert_values_kept(page, data)

    @pytest.mark.parametrize("day", [
        "2026-02-30", "2025-02-29", "2026-13-01", "2026-00-10",
        "31-12-2026", "31/12/2026", "2026/01/15", "tomorrow",
    ])
    def test_invalid_date_is_rejected(self, auth_client, day):
        data = expense_data(date=day)
        page = assert_rejected(auth_client, data, DATE_MSG)
        assert_values_kept(page, data)

    def test_description_over_200_characters_is_rejected(self, auth_client):
        data = expense_data(description="a" * 201)
        page = assert_rejected(auth_client, data, DESCRIPTION_MSG)
        assert_values_kept(page, data)

    def test_error_uses_auth_error_class(self, auth_client):
        page = assert_rejected(auth_client, expense_data(amount="0"), AMOUNT_MSG)
        assert any(
            "auth-error" in attrs.get("class", "").split() for _, attrs in page.tags
        )

    def test_kept_values_are_html_escaped(self, auth_client):
        payload = '"><script>alert(1)</script>'
        data = expense_data(amount="0", description=payload)
        page = assert_rejected(auth_client, data, AMOUNT_MSG)
        assert "<script>alert(1)</script>" not in page.html
        assert page.value("description") == payload


# ------------------------------------------------------------------ #
# Profile page                                                        #
# ------------------------------------------------------------------ #

class TestProfile:
    def test_profile_has_add_expense_link_to_the_form(self, auth_client):
        href = Page(auth_client.get("/profile")).link("Add expense")
        assert href == ADD_URL
        assert auth_client.get(href).status_code == 200

    @pytest.mark.parametrize("url", ["/profile", "/profile?added=0"])
    def test_profile_without_added_flag_has_no_message(self, auth_client, url):
        assert ADDED_MSG not in Page(auth_client.get(url)).text

    def test_profile_with_added_flag_shows_message(self, auth_client):
        page = Page(auth_client.get("/profile?added=1"))
        assert page.status == 200
        assert ADDED_MSG in page.text

    def test_adding_expense_updates_message_count_and_total(
        self, app, auth_client
    ):
        from flask import template_rendered

        contexts = []

        def record(sender, template, context, **extra):
            contexts.append(context)

        with template_rendered.connected_to(record, app):
            response = auth_client.post(
                ADD_URL, data=expense_data(), follow_redirects=True
            )
        page = Page(response)

        assert page.status == 200
        assert ADDED_MSG in page.text
        assert "रू446.74" in page.text
        assert contexts[-1]["stats"]["transaction_count"] == 9
        assert len(all_expenses()) == 9

    def test_new_expense_appears_in_list_and_food_breakdown(self, auth_client):
        page = Page(auth_client.post(
            ADD_URL, data=expense_data(), follow_redirects=True
        ))
        assert any(
            "Lunch" in page.words(row) and "रू100.50" in page.words(row)
            for row in page.rows
        ), "Expected a transaction row for the new expense"
        # Seeded Food is 45.50 + 25.74, plus the new 100.50.
        assert "रू171.74" in page.text, "Food breakdown should include the expense"

    def test_refresh_after_saving_does_not_add_a_second_copy(self, auth_client):
        response = auth_client.post(ADD_URL, data=expense_data())
        location = response.headers["Location"]
        auth_client.get(location)
        auth_client.get(location)
        assert len(all_expenses()) == 9

    def test_expense_without_description_shows_dash(self, auth_client):
        page = Page(auth_client.post(
            ADD_URL,
            data=expense_data(amount="77", category="Health", description=""),
            follow_redirects=True,
        ))
        rows = [page.words(r) for r in page.rows if "रू77.00" in page.words(r)]
        assert rows, "Expected a transaction row for the new expense"
        assert "—" in rows[0]

    def test_large_amount_uses_indian_digit_grouping(self, auth_client):
        page = Page(auth_client.post(
            ADD_URL,
            data=expense_data(amount="10000000"),
            follow_redirects=True,
        ))
        assert "रू1,00,00,000.00" in page.text
        assert "$" not in page.text

    def test_description_is_escaped_in_the_list(self, auth_client):
        page = Page(auth_client.post(
            ADD_URL,
            data=expense_data(description="<b>bold</b>"),
            follow_redirects=True,
        ))
        assert "<b>bold</b>" not in page.html
        assert "<b>bold</b>" in page.text

    def test_other_user_does_not_see_new_expense(self, app, auth_client):
        auth_client.post(ADD_URL, data=expense_data(description="Private lunch"))
        db.create_user("Other", "other@spendly.com", "password123")
        other = app.test_client()
        log_in(other, "other@spendly.com", "password123")

        page = Page(other.get("/profile"))

        assert page.status == 200
        assert "Private lunch" not in page.text
        assert "रू100.50" not in page.text


# ------------------------------------------------------------------ #
# create_expense                                                      #
# ------------------------------------------------------------------ #

class TestCreateExpense:
    def test_create_expense_inserts_one_row(self):
        before = len(all_expenses())
        db.create_expense(demo_id(), 12.34, "Bills", "2026-01-15", "Water")
        rows = all_expenses()
        assert len(rows) == before + 1
        row = rows[-1]
        assert (
            row["user_id"], row["amount"], row["category"],
            row["date"], row["description"],
        ) == (demo_id(), 12.34, "Bills", "2026-01-15", "Water")

    def test_create_expense_none_description_is_null(self):
        db.create_expense(demo_id(), 5.0, "Other", "2026-01-15", None)
        assert all_expenses()[-1]["description"] is None

    def test_create_expense_unknown_user_violates_foreign_key(self):
        before = all_expenses()
        with pytest.raises(sqlite3.IntegrityError):
            db.create_expense(999999, 5.0, "Other", "2026-01-15", None)
        assert all_expenses() == before
