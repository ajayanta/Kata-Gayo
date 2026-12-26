"""Spec tests for Step 9: Delete Expense (.claude/specs/09-delete-expense.md).

Every test runs against its own temporary database. database.db.DB_PATH is
patched before `app` is imported, because importing it creates and seeds the
database, and the real expense_tracker.db must never be touched.
"""

import re
import sys
import tempfile
from datetime import date
from pathlib import Path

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

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
BILL = "Electricity bill"
DELETED_MSG = "Expense deleted."

# 99999 does not exist; 2**63 is one more than SQLite can store.
MISSING_IDS = [99999, 2**63]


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
    db.create_user("Other", "other@spendly.com", "password123")
    other = app.test_client()
    log_in(other, "other@spendly.com", "password123")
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


def bill():
    return execute("SELECT * FROM expenses WHERE description = ?", (BILL,))[0]


def delete_url(expense_id):
    return f"/expenses/{expense_id}/delete"


def body(response):
    return response.get_data(as_text=True)


def delete_hrefs(response):
    return re.findall(r'href="(/expenses/\d+/delete)"', body(response))


class TestDeleteLinks:
    def test_each_row_links_to_its_own_delete_page(self, auth_client):
        rows = execute("SELECT id FROM expenses ORDER BY date DESC, id DESC")
        expected = [delete_url(row["id"]) for row in rows]
        assert delete_hrefs(auth_client.get("/profile")) == expected

    def test_date_filtered_rows_have_delete_links(self, auth_client):
        day = bill()["date"]
        response = auth_client.get(f"/profile?from={day}&to={day}")
        assert delete_hrefs(response) == [delete_url(bill()["id"])]


class TestConfirmationPage:
    def test_shows_the_expense_and_asks_for_confirmation(self, auth_client):
        row = bill()
        response = auth_client.get(delete_url(row["id"]))
        page = body(response)
        shown = date.fromisoformat(row["date"]).strftime("%d %b %Y")

        assert response.status_code == 200
        for text in ("रू120.00", "Bills", shown, BILL, "cannot be undone"):
            assert text in page
        assert re.search(rf'<form method="POST" action="{delete_url(row["id"])}"', page)
        assert re.search(r'<a href="/profile">Cancel</a>', page)

    def test_missing_description_shows_a_dash(self, auth_client):
        user_id = bill()["user_id"]
        new_id = db.create_expense(user_id, 5.0, "Other", "2026-01-01", None)
        assert "<dd>—</dd>" in body(auth_client.get(delete_url(new_id)))

    @pytest.mark.parametrize("method", ["get", "head"])
    def test_reading_never_deletes(self, auth_client, method):
        before = all_expenses()
        response = getattr(auth_client, method)(delete_url(bill()["id"]))
        assert response.status_code == 200
        assert all_expenses() == before


class TestDeleting:
    def test_post_removes_only_that_expense(self, auth_client):
        target = bill()["id"]
        expected = [row for row in all_expenses() if row["id"] != target]

        response = auth_client.post(delete_url(target))

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/profile?deleted=1")
        assert all_expenses() == expected

    def test_profile_reflects_the_deletion(self, auth_client):
        response = auth_client.post(delete_url(bill()["id"]), follow_redirects=True)
        page = body(response)

        assert DELETED_MSG in page
        assert "रू226.24" in page
        assert len(delete_hrefs(response)) == 7
        assert re.search(r'profile-stat-value">Food<', page)
        assert "Bills" not in page

    def test_message_is_absent_without_the_flag(self, auth_client):
        assert DELETED_MSG not in body(auth_client.get("/profile"))

    def test_deleting_everything_shows_the_empty_state(self, auth_client):
        for row in all_expenses():
            auth_client.post(delete_url(row["id"]))

        page = body(auth_client.get("/profile"))

        assert "No expenses yet." in page
        assert "रू0.00" in page
        assert re.search(r'profile-stat-value">—<', page)

    def test_form_fields_cannot_choose_another_expense(self, auth_client):
        target = bill()["id"]
        other = next(row["id"] for row in all_expenses() if row["id"] != target)

        auth_client.post(delete_url(target), data={"id": other, "user_id": 999})

        remaining = [row["id"] for row in all_expenses()]
        assert target not in remaining
        assert other in remaining


class TestAccess:
    @pytest.mark.parametrize("method", ["get", "post"])
    @pytest.mark.parametrize("expense_id", MISSING_IDS)
    def test_missing_expense_is_404(self, auth_client, method, expense_id):
        before = all_expenses()
        response = getattr(auth_client, method)(delete_url(expense_id))
        assert response.status_code == 404
        assert all_expenses() == before

    def test_deleting_twice_is_404(self, auth_client):
        url = delete_url(bill()["id"])
        auth_client.post(url)
        assert auth_client.post(url).status_code == 404
        assert len(all_expenses()) == 7

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_another_users_expense_is_404(self, other_client, method):
        before = all_expenses()
        response = getattr(other_client, method)(delete_url(bill()["id"]))
        assert response.status_code == 404
        assert all_expenses() == before

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_signed_out_is_redirected_to_login(self, client, method):
        before = all_expenses()
        response = getattr(client, method)(delete_url(bill()["id"]))
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")
        assert all_expenses() == before

    def test_removed_user_is_signed_out(self, other_client):
        execute("DELETE FROM users WHERE email = ?", ("other@spendly.com",))

        response = other_client.post(delete_url(bill()["id"]))

        assert response.headers["Location"].endswith("/login")
        with other_client.session_transaction() as session:
            assert "user_id" not in session


class TestRemoveExpense:
    def test_returns_true_once_then_false(self):
        row = bill()
        assert db.remove_expense(row["id"], row["user_id"]) is True
        assert db.remove_expense(row["id"], row["user_id"]) is False

    def test_wrong_user_deletes_nothing(self):
        row = bill()
        assert db.remove_expense(row["id"], row["user_id"] + 1) is False
        assert bill() == row


class TestConventions:
    def test_template_extends_base_without_inline_style_or_script(self):
        template = (ROOT / "templates" / "delete_expense.html").read_text(
            encoding="utf-8"
        )
        assert template.startswith('{% extends "base.html" %}')
        assert "<style" not in template
        assert "<script" not in template
        assert "style=" not in template

    def test_css_uses_variables_not_hex_colours(self):
        css = (ROOT / "static" / "css" / "delete_expense.css").read_text(
            encoding="utf-8"
        )
        assert not re.search(r":[^;{}]*#[0-9a-fA-F]{3,8}\b", css)
