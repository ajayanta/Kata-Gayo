import importlib

import pytest
from werkzeug.security import check_password_hash

from database import db

VALID = {
    "name": "Asha Rao",
    "email": "asha@example.com",
    "password": "secret123",
    "confirm_password": "secret123",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Patch before importing app: the import initialises and seeds the database.
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    app_module = importlib.import_module("app")
    db.init_db()
    db.seed_db()
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def query(sql, params=()):
    conn = db.get_db()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def user_count():
    return query("SELECT COUNT(*) FROM users")[0]


def test_get_shows_form(client):
    response = client.get("/register")
    assert response.status_code == 200
    assert b"Create your account" in response.data


def test_valid_post_creates_user_and_redirects(client):
    response = client.post("/register", data=VALID)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login?registered=1")

    user = query("SELECT * FROM users WHERE email = ?", (VALID["email"],))
    assert user["name"] == VALID["name"]
    assert user["password_hash"] != VALID["password"]
    assert check_password_hash(user["password_hash"], VALID["password"])


def test_success_message_only_after_registering(client):
    message = b"Account created. Please sign in."
    assert message in client.get("/login?registered=1").data
    assert message not in client.get("/login").data


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"email": "demo@spendly.com"}, "already exists"),
        ({"email": "  DEMO@Spendly.com "}, "already exists"),
        ({"password": "short12", "confirm_password": "short12"}, "at least 8 characters"),
        ({"confirm_password": "secret124"}, "Passwords do not match"),
        ({"confirm_password": ""}, "All fields are required"),
        ({"name": "   "}, "All fields are required"),
        ({"email": "asha.example.com"}, "valid email"),
    ],
)
def test_invalid_post_adds_no_user(client, changes, message):
    before = user_count()
    response = client.post("/register", data={**VALID, **changes})
    assert response.status_code == 200
    assert message in response.get_data(as_text=True)
    assert user_count() == before


def test_missing_fields_show_error(client):
    before = user_count()
    response = client.post("/register", data={})
    assert response.status_code == 200
    assert b"All fields are required" in response.data
    assert user_count() == before


def test_error_keeps_name_and_email_but_not_password(client):
    response = client.post("/register", data={**VALID, "password": "short12"})
    html = response.get_data(as_text=True)
    assert 'value="Asha Rao"' in html
    assert 'value="asha@example.com"' in html
    assert "short12" not in html
