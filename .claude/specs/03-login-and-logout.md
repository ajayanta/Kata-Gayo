# Spec: Login and Logout

## Overview
Let a registered user sign in and sign out. `GET /login` already renders
`login.html`, but submitting the form fails because the route does not accept
`POST`, and `GET /logout` is still a placeholder. This step checks the submitted
email and password against `users`, keeps the signed-in user in Flask's session,
clears it on sign out, and makes the navigation bar reflect which state the
visitor is in. Later steps (profile and expenses) rely on this session to know
whose data to show.

## Depends on
- Step 1: Database setup (`users` table, `get_db()`, seeded demo user)
- Step 2: Registration (accounts with werkzeug password hashes, the
  `?registered=1` success message)

## Routes
No new URLs. One route gains a method and one stub is implemented:
- `GET /login` — render the sign-in form; redirect to the landing page if
  already signed in — public
- `POST /login` — check the credentials and start a session — public
- `GET /logout` — clear the session and redirect to the landing page — public
  (harmless when nobody is signed in)

One existing route changes behaviour:
- `GET, POST /register` — redirect to the landing page if already signed in

## Database changes
No database changes. The `users` table in `database/db.py` already has `email`
(`UNIQUE`) and `password_hash`.

One new helper in `database/db.py`:
- `get_user_by_email(email)` — returns the matching row (`id`, `name`, `email`,
  `password_hash`) or `None`, and closes the connection.

## Templates
- **Create:** none
- **Modify:**
  - `templates/base.html` — when `session.user_id` is set, the nav shows the
    user's name and a "Sign out" link in place of "Sign in" and "Get started"
  - `templates/login.html` — use `url_for('login')` for the form action instead
    of the hardcoded `/login`; keep the submitted email in its field after an
    error (never the password)

## Files to change
- `app.py` — set `app.secret_key`, accept `GET` and `POST` on `/login`,
  implement `/logout`, redirect signed-in users away from `/login` and
  `/register`
- `database/db.py` — add `get_user_by_email()`
- `templates/base.html` — as above
- `templates/login.html` — as above
- `static/css/style.css` — style for the user's name in the nav
- `CLAUDE.md` — update the `/login` and `/logout` rows in the route table

## Files to create
- `tests/test_login_logout.py` — tests for the definition of done

## New dependencies
No new dependencies. `session` comes with Flask and `check_password_hash` with
werkzeug.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; verify them with `check_password_hash`
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All DB logic lives in `database/db.py`, none in the routes
- Use `url_for()` for internal links, form actions and redirects
- Read the secret key from the `SECRET_KEY` environment variable and fall back
  to `secrets.token_hex(32)`. Never commit a fixed key. With the fallback,
  restarting the server signs everyone out
- Strip and lowercase the email, as registration does; do not strip the password
- Both fields are required. Do not apply the 8-character minimum at sign in (the
  demo password is `demo123`)
- An unknown email and a wrong password show the same message:
  "Invalid email or password."
- On an error, re-render `login.html` with `error` and the email
- On success, call `session.clear()`, store only `user_id` and `user_name`, then
  redirect to `url_for('landing')`. `/profile` is still a stub
- "Sign out" must stay visible on narrow screens, where `style.css` hides nav
  links that are not `.nav-cta`
- Do not implement any other stub route or protect any with a login check

## Definition of done
- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to `/`
- [ ] `DEMO@Spendly.com` with surrounding spaces also signs in
- [ ] A newly registered account can sign in with its password
- [ ] A wrong password and an unknown email both show "Invalid email or
      password." and do not sign in
- [ ] Empty fields are rejected, including when the browser check is bypassed
- [ ] After an error, the email is still filled in and the password is empty
- [ ] While signed in, the nav shows the user's name and "Sign out", on every
      page, and "Sign out" is visible at a mobile width
- [ ] While signed in, `/login` and `/register` redirect to `/`
- [ ] "Sign out" redirects to `/` and the nav shows "Sign in" and "Get started"
- [ ] Visiting `/logout` while signed out redirects to `/` without an error
- [ ] The session cookie contains no password or password hash
- [ ] `pytest` passes
- [ ] The app starts on port 5001 without errors
