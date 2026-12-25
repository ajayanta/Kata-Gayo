# Spec: Edit Expense

## Overview
Signed-in users can record expenses, but a typo in the amount, category or date
stays there for good. This step replaces the `/expenses/<id>/edit` stub with a
form, pre-filled with the saved expense, that updates it in place. A user can
only see and change their own expenses. After saving, the user lands on the
profile page, where the summary stats, transaction list and category breakdown
reflect the change. Deleting (Step 9) will build on the same ownership check and
the same per-row actions.

## Depends on
- Step 1: Database setup (`expenses` table)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 5: Backend connection (the profile page reads from the database)
- Step 6: Date filter (how older expenses are reached)
- Step 7: Add expense (`parse_expense_form`, `CATEGORIES`, the form layout)

## Routes
No new paths. The existing stub becomes a real route:
- `GET /expenses/<int:id>/edit` — show the form filled with the saved expense —
  logged-in only
- `POST /expenses/<int:id>/edit` — validate and save the changes, then redirect
  to `/profile?updated=1` — logged-in only

A signed-out request with either method redirects to `/login`. An expense that
does not exist, or belongs to another user, returns 404 for both methods.

`GET /profile` gains an optional `updated=1` parameter that shows the message
"Expense updated."

## Database changes
No database changes. The `expenses` table in `database/db.py` already has every
column needed. `created_at` keeps its original value when an expense is edited.

## Templates
- **Create:**
  - `templates/edit_expense.html` — extends `base.html`, titled "Edit expense",
    with a "Save changes" button and a "Cancel" link to `url_for('profile')`
  - `templates/_expense_fields.html` — the amount, category, date and
    description fields, included by both the add and edit forms (a partial, so
    it does not extend `base.html`)
- **Modify:**
  - `templates/add_expense.html` — use the shared fields partial, with no change
    in behaviour
  - `templates/profile.html` — add an actions column to the transaction table
    with an "Edit" link to `url_for('edit_expense', id=t.id)` on each row,
    update the empty row's `colspan` to 5, and show "Expense updated." when
    `updated=1` is in the URL

## Files to change
- `app.py` — replace the stub with the `GET`/`POST` route, pass each
  transaction's `id` and the `updated` flag to the profile template
- `database/db.py` — add
  `update_expense(expense_id, user_id, amount, category, date, description)`
- `database/queries.py` — add `get_expense(expense_id, user_id)`, and include
  `id` in the rows from `get_recent_transactions`
- `templates/add_expense.html` — as above
- `templates/profile.html` — as above
- `static/css/profile.css` — style the "Edit" link and place it in the stacked
  row layout at narrow widths
- `tests/test_backend_connection.py` — add `id` to the expected transaction keys
- `CLAUDE.md` — mark `GET, POST /expenses/<id>/edit` as implemented in the route
  table

## Files to create
- `templates/edit_expense.html`
- `templates/_expense_fields.html`
- `tests/test_edit_expense.py` — tests for the definition of done

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html` (the fields partial is included, not a page)
- No inline styles and no JavaScript
- The read lives in `database/queries.py` and the update in `database/db.py`,
  never in the route
- Both `get_expense` and `update_expense` filter on `id` **and** `user_id`
- Take `user_id` from the session only, never from the form
- Check ownership before validating, so another user's expense returns 404 even
  for invalid input
- Use `abort(404)` for a missing expense
- If the session's user no longer exists, clear the session and redirect to
  `/login`, as `/expenses/add` does
- Reuse `parse_expense_form`, so add and edit have the same validation and
  messages
- Fill the amount field with two decimal places (`45.50`), and leave the
  description empty when it is `NULL`
- Redirect after a successful `POST`
- Invalid input re-renders the form with status 200, keeps the submitted values
  and changes nothing
- Do not implement the delete stub

## Out of scope
- Deleting expenses (Step 9)
- Returning to the previous date filter after saving. The profile opens
  unfiltered, as it does after adding, so an expense older than the 10 most
  recent is not visible there without filtering again

## Definition of done
Checked on a freshly seeded database, signed in as `demo@spendly.com` /
`demo123`.

- [ ] Every transaction on the profile page has an "Edit" link, including rows
      shown by a date filter
- [ ] "Edit" opens the form with that expense's amount, category, date and
      description
- [ ] Changing the ₹120.00 electricity bill to ₹150.00 returns to the profile
      page with "Expense updated.", 8 transactions and a total of ₹376.24
- [ ] Changing an expense's category or date is reflected in the breakdown, the
      transaction order and the date filter
- [ ] Clearing the description saves and shows "—"
- [ ] Each invalid input listed in the Step 7 spec shows its message, keeps the
      typed values and changes nothing
- [ ] "Cancel" returns to the profile page without saving
- [ ] `/expenses/99999/edit` returns 404
- [ ] Another user gets 404 when opening or submitting the demo user's expense,
      and the expense is unchanged
- [ ] Opening or submitting the form while signed out redirects to `/login`
- [ ] Adding an expense still works as before
- [ ] The transaction list and the form are usable at a mobile width
- [ ] `pytest` passes
