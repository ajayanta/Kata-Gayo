import importlib

import pytest

from database import db

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
INVALID = "Invalid email or password."


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Patch before importing app: the import initialises and seeds the database.
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    app_module = importlib.import_module("app")
    db.init_db()
    db.seed_db()
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def session_data(client):
    with client.session_transaction() as session:
        return dict(session)


def user_count():
    conn = db.get_db()
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()


@pytest.mark.parametrize("email", ["demo@spendly.com", "  DEMO@Spendly.com "])
def test_sign_in_redirects_and_stores_only_id_and_name(client, email):
    response = client.post("/login", data={**DEMO, "email": email})
    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    assert set(session_data(client)) == {"user_id", "user_name"}
    assert session_data(client)["user_name"] == "Demo User"


def test_new_account_can_sign_in(client):
    account = {"email": "asha@example.com", "password": "secret123"}
    client.post(
        "/register",
        data={**account, "name": "Asha Rao", "confirm_password": "secret123"},
    )
    assert client.post("/login", data=account).status_code == 302
    assert session_data(client)["user_name"] == "Asha Rao"


@pytest.mark.parametrize(
    "data, message",
    [
        ({**DEMO, "password": "wrong-password"}, INVALID),
        ({**DEMO, "password": " demo123 "}, INVALID),
        ({**DEMO, "email": "nobody@example.com"}, INVALID),
        ({**DEMO, "email": "   "}, "All fields are required."),
        ({**DEMO, "password": ""}, "All fields are required."),
        ({}, "All fields are required."),
    ],
)
def test_failed_sign_in(client, data, message):
    response = client.post("/login", data=data)
    assert response.status_code == 200
    assert message in response.get_data(as_text=True)
    assert session_data(client) == {}


def test_error_keeps_email_but_not_password(client):
    response = client.post("/login", data={**DEMO, "password": "wrong-password"})
    html = response.get_data(as_text=True)
    assert 'value="demo@spendly.com"' in html
    assert "wrong-password" not in html


@pytest.mark.parametrize("path", ["/", "/terms", "/privacy"])
def test_nav_reflects_sign_in_state(client, path):
    signed_out = client.get(path).get_data(as_text=True)
    assert "Get started" in signed_out
    assert "Sign out" not in signed_out

    client.post("/login", data=DEMO)
    signed_in = client.get(path, follow_redirects=True).get_data(as_text=True)
    assert "Demo User" in signed_in
    assert "Sign out" in signed_in
    assert "Get started" not in signed_in


@pytest.mark.parametrize("path", ["/", "/login", "/register"])
def test_signed_in_user_is_redirected_from_auth_pages(client, path):
    client.post("/login", data=DEMO)
    response = client.get(path)
    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"


def test_signed_in_user_cannot_register_another_account(client):
    client.post("/login", data=DEMO)
    before = user_count()
    response = client.post(
        "/register",
        data={
            "name": "Asha Rao",
            "email": "asha@example.com",
            "password": "secret123",
            "confirm_password": "secret123",
        },
    )
    assert response.status_code == 302
    assert user_count() == before


def test_logout_clears_session(client):
    client.post("/login", data=DEMO)
    response = client.get("/logout")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    assert session_data(client) == {}
    assert b"Get started" in client.get("/").data


def test_logout_while_signed_out(client):
    response = client.get("/logout")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
