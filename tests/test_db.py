import os
import sqlite3
from datetime import date

import pytest
from werkzeug.security import check_password_hash

from database import db

ORIGINAL_DB_PATH = db.DB_PATH
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATEGORIES = {"Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other"}


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()


def test_db_path_anchored_to_project_root():
    assert os.path.isabs(ORIGINAL_DB_PATH)
    assert os.path.dirname(ORIGINAL_DB_PATH) == PROJECT_ROOT


def test_init_db_idempotent(tmp_db):
    db.init_db()
    conn = db.get_db()
    names = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    conn.close()
    assert names == {"users", "expenses"}


def test_seed_creates_demo_data(tmp_db):
    db.seed_db()
    conn = db.get_db()
    users = conn.execute("SELECT * FROM users").fetchall()
    expenses = conn.execute("SELECT * FROM expenses").fetchall()
    conn.close()

    assert len(users) == 1
    assert users[0]["email"] == "demo@spendly.com"
    assert users[0]["password_hash"] != "demo123"
    assert check_password_hash(users[0]["password_hash"], "demo123")

    assert len(expenses) == 8
    assert {e["category"] for e in expenses} == CATEGORIES
    month_prefix = date.today().strftime("%Y-%m")
    assert all(e["date"].startswith(month_prefix) for e in expenses)
    assert all(e["user_id"] == users[0]["id"] for e in expenses)


def test_seed_no_duplicates(tmp_db):
    db.seed_db()
    db.seed_db()
    conn = db.get_db()
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0] == 8
    conn.close()


def test_foreign_keys_enforced(tmp_db):
    conn = db.get_db()
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
            (999, 10.0, "Food", "2026-01-01"),
        )
    conn.close()


def test_unique_email(tmp_db):
    conn = db.get_db()
    sql = "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)"
    conn.execute(sql, ("A", "a@example.com", "h"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, ("B", "a@example.com", "h"))
    conn.close()


def test_row_factory_named_access(tmp_db):
    db.seed_db()
    conn = db.get_db()
    row = conn.execute("SELECT email FROM users").fetchone()
    conn.close()
    assert row["email"] == "demo@spendly.com"


def test_parameterized_query_safe_with_hostile_input(tmp_db):
    hostile = "x'; DROP TABLE users;--"
    conn = db.get_db()
    conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        ("Eve", hostile, "h"),
    )
    conn.commit()
    row = conn.execute("SELECT email FROM users WHERE email = ?", (hostile,)).fetchone()
    conn.close()
    assert row["email"] == hostile
