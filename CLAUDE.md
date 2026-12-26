# CLAUDE.md

## Project overview

Spendly is a lightweight personal expense tracker built with Flask and SQLite.

---

## Currency

- All amounts are in **NPR (रू)**, not USD. Use the `रू` symbol and lakh/crore digit grouping in templates, seed data and any UI text. Never use `$`.

---

## Architecture
```
spendly/
├── app.py              # All routes — single file, no blueprints
├── database/
│   ├── db.py           # SQLite helpers: get_db(), init_db(), seed_db()
│   └── queries.py      # Read queries for pages
├── templates/
│   ├── base.html       # Shared layout — all templates must extend this
│   └── *.html          # One template per page
├── static/
│   ├── css/
│   │   ├── style.css       # Global styles
│   │   └── landing.css     # Landing-page-only styles
│   └── js/
│       └── main.js         # Vanilla JS only
└── requirements.txt
```

**Where things belong:**
- New routes → `app.py` only, no blueprints
- DB logic → `database/db.py`, or `database/queries.py` for page read queries; never inline in routes
- New pages → new `.html` file extending `base.html`
- Page-specific styles → new `.css` file, not inline `<style>` tags

---

## Code style

- Python: PEP 8, snake_case for all variables and functions
- Templates: Jinja2 with `url_for()` for every internal link — never hardcode URLs
- Route functions: one responsibility only — fetch data, render template, done
- DB queries: always use parameterized queries (`?` placeholders) — never f-strings in SQL
- Error handling: use `abort()` for HTTP errors, not bare `return "error string"`

---

## Tech constraints

- **Flask only** — no FastAPI, no Django, no other web frameworks
- **SQLite only** — no PostgreSQL, no SQLAlchemy ORM, no external DB
- **Vanilla JS only** — no React, no jQuery, no npm packages
- **No new pip packages** — work within `requirements.txt` as-is unless explicitly told otherwise
- Python 3.10+ assumed — f-strings and `match` statements are fine

---

## Subagent Policy
- Always use a builtin explore subagent for codebase exploration 
  before implementing any new feature
- Always use a subagent to verify test results 
  after any implementation
- When asked to plan, delegate codebase research 
  to a subagent before presenting the plan
- always use a builtin plan subagent in plan mode

---

## Commands
```bash
# Setup
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Run dev server (port 5001)                /
python app.py

# Run all tests
pytest

# Run a specific test file
pytest tests/test_foo.py

# Run a specific test by name
pytest -k "test_name"

# Run tests with output visible
pytest -s
```

---

## Implemented vs stub routes

| Route | Status |
|---|---|
| `GET /` | Implemented — renders `landing.html`; signed-in users are redirected to `/profile` |
| `GET, POST /register` | Implemented — renders `register.html`, creates the account |
| `GET, POST /login` | Implemented — renders `login.html`, signs the user in and redirects to `/profile` |
| `GET /logout` | Implemented — signs the user out, redirects to `/` |
| `GET /profile` | Implemented — renders `profile.html` from the signed-in user's data, optionally limited by `?from=&to=` dates, signed-in users only |
| `GET, POST /expenses/add` | Implemented — renders `add_expense.html`, saves the expense and redirects to `/profile?added=1`, signed-in users only |
| `GET, POST /expenses/<id>/edit` | Implemented — renders `edit_expense.html`, updates the signed-in user's own expense and redirects to `/profile?updated=1`; 404 for any other id, signed-in users only |
| `GET, POST /expenses/<id>/delete` | Implemented — renders `delete_expense.html` to confirm, deletes the signed-in user's own expense on `POST` and redirects to `/profile?deleted=1`; 404 for any other id, signed-in users only |

**Do not implement a stub route unless the active task explicitly targets that step.**

---

## Warnings and things to avoid

- **Never use raw string returns for stub routes** once a step is implemented — always render a template
- **Never hardcode URLs** in templates — always use `url_for()`
- **Never put DB logic in route functions** — it belongs in `database/db.py` or `database/queries.py`
- **Never install new packages** mid-feature without flagging it — keep `requirements.txt` in sync
- **Never use JS frameworks** — the frontend is intentionally vanilla
- **`database/db.py` provides `get_db()`, `init_db()` and `seed_db()`** — the DB file is `expense_tracker.db` in the project root (gitignored); `app.py` runs `init_db()` and `seed_db()` at import, so tests must patch `db.DB_PATH` before importing `app`
- **FK enforcement is manual** — SQLite foreign keys are off by default; `get_db()` must run `PRAGMA foreign_keys = ON` on every connection
- The app runs on **port 5001**, not the Flask default 5000 — don't change this