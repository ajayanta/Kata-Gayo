import importlib
import re
from pathlib import Path

import pytest

from database import db

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "profile.html"


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Patch before importing app: the import initialises and seeds the database.
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    app_module = importlib.import_module("app")
    db.init_db()
    db.seed_db()
    conn = db.get_db()
    conn.execute(
        "UPDATE users SET created_at = ? WHERE email = ?",
        ("2026-01-15 10:00:00", DEMO["email"]),
    )
    conn.commit()
    conn.close()
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def profile_page(client):
    client.post("/login", data=DEMO)
    response = client.get("/profile")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_signed_out_redirects_to_login(client):
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_signing_out_protects_the_page_again(client):
    profile_page(client)
    client.get("/logout")
    assert client.get("/profile").status_code == 302


def test_user_card_and_stats(client):
    page = profile_page(client)
    assert "demo@spendly.com" in page
    assert "Member since January 2026" in page
    values = re.findall(r'class="profile-stat-value">(.*?)<', page)
    assert values == ["रू346.24", "8", "Bills"]


def test_transactions_and_breakdown(client):
    page = profile_page(client)
    assert page.count('class="profile-tx-row"') == 8
    assert page.count('class="profile-breakdown-row ') == 7
    shares = re.findall(r'<progress[^>]* value="(\d+)"', page)
    assert sum(int(share) for share in shares) == 100


def test_amounts_add_up_to_the_total(client):
    page = profile_page(client)
    for pattern in (
        r'<td class="profile-amount">रू([\d,.]+)<',
        r'class="profile-breakdown-amount">रू([\d,.]+)<',
    ):
        amounts = [float(a.replace(",", "")) for a in re.findall(pattern, page)]
        assert sum(amounts) == pytest.approx(346.24)
    assert "$" not in page


def test_nav_shows_signed_in_state_and_profile_link(client):
    page = profile_page(client)
    assert '<a href="/profile" class="nav-user">Demo User</a>' in page
    assert "Sign out" in page
    client.get("/logout")
    assert 'href="/profile"' not in client.get("/").get_data(as_text=True)


def test_template_has_no_hex_colours_or_inline_styles():
    template = TEMPLATE.read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", template)
    assert "style=" not in template
    assert "<style" not in template
