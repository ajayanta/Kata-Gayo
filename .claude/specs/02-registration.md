# Spec: Registration

## Overview
Make the existing registration page work. `GET /register` already renders
`register.html`, but submitting the form fails because the route does not
accept `POST`. This step validates the submitted name, email, password and password confirmation,
creates a row in `users` with a hashed password, and sends the new user to the
sign-in page. It builds on the data layer from Step 1 and provides the accounts
that later steps (sign in, sign out, profile, expenses) rely on.

## Depends on
- Step 1: Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
No new URLs. One existing route gains a method:
- `GET /register` — render the empty registration form — public
- `POST /register` — validate input and create the account — public

## Database changes
No database changes. The `users` table in `database/db.py` already has `name`,
`email` (`UNIQUE`), `password_hash` and `created_at`.

One new helper in `database/db.py`:
- `create_user(name, email, password)` — hashes the password, inserts the row,
  commits, closes the connection and returns the new user id. Returns `None`
  if the email is already registered (catch `sqlite3.IntegrityError`).

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html` — use `url_for('register')` for the form action
    instead of the hardcoded `/register`; keep the submitted name and email in
    their fields after an error (never the password); add `minlength="8"` to
    the password input; add a required `confirm_password` field
  - `templates/login.html` — show "Account created. Please sign in." when the
    URL has `?registered=1`

## Files to change
- `app.py` — accept `GET` and `POST` on `/register`, validate, call
  `create_user()`, redirect on success
- `database/db.py` — add `create_user()`
- `templates/register.html` — as above
- `templates/login.html` — as above
- `static/css/style.css` — add an `.auth-success` style beside `.auth-error`
- `CLAUDE.md` — update the `/register` row in the route table

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All DB logic lives in `database/db.py`, none in the route
- Use `url_for()` for internal links, form actions and redirects
- Validate on the server, even where the HTML already validates:
  - Strip surrounding whitespace from name and email; lowercase the email
  - All four fields are required
  - Email must contain `@`
  - Password must be at least 8 characters and is not stripped
  - `confirm_password` must match the password exactly
- On a validation error or duplicate email, re-render `register.html` with an
  `error` message
- On success, redirect to `url_for('login', registered=1)` so that refreshing
  the page does not submit the form again
- Do not log the user in, and do not add sessions or a `SECRET_KEY`; that
  belongs to the sign-in step
- Do not implement `POST /login` or any stub route

## Definition of done
- [ ] `GET /register` shows the form
- [ ] Submitting a valid name, email and password redirects to
      `/login?registered=1` and shows the success message
- [ ] The new row is in `users` and `password_hash` is not the plain password
- [ ] Registering `demo@spendly.com` shows a duplicate-email error and adds no row
- [ ] Registering `DEMO@Spendly.com` is also rejected as a duplicate
- [ ] A password shorter than 8 characters is rejected, including when the
      browser check is bypassed
- [ ] Two different passwords show "Passwords do not match." and add no row
- [ ] A name containing only spaces is rejected
- [ ] After an error, name and email are still filled in and both password fields are empty
- [ ] The app starts on port 5001 without errors
