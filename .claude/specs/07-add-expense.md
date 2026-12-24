# Spec: Add Expense

## Overview
Signed-in users can see their spending on the profile page, but the only
expenses in the app are the seeded demo rows. This step replaces the
`/expenses/add` stub with a form that records an expense (amount, category,
date and an optional description) against the signed-in user. After saving, the
user lands on the profile page, where the summary stats, transaction list and
category breakdown include the new expense. It is the first step that lets a
user put their own data into Spendly, and the one that editing (Step 8) and
deleting (Step 9) build on.

## Depends on
- Step 1: Database setup (`expenses` table)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 5: Backend connection (the profile page reads from the database)
- Step 6: Date filter (the profile page the new expense appears on)

## Routes
No new paths. The existing stub becomes a real route:
- `GET /expenses/add` — show the empty form, with the date set to today —
  logged-in only
- `POST /expenses/add` — validate and save the expense, then redirect to
  `/profile?added=1` — logged-in only

A signed-out request with either method redirects to `/login`.

`GET /profile` gains an optional `added=1` parameter that shows the message
"Expense added."

## Database changes
No database changes. The `expenses` table in `database/db.py` already has
`user_id`, `amount`, `category`, `date`, `description` and `created_at`.

## Templates
- **Create:** `templates/add_expense.html`
  - Extends `base.html`, with a `POST` form to `url_for('add_expense')`
  - Fields: `amount` (number, `step="0.01"`, `min="0.01"`, labelled in ₹),
    `category` (select), `date` (date), `description` (text, `maxlength="200"`,
    marked optional)
  - "Add expense" submit button and a "Cancel" link to `url_for('profile')`
  - Shows the validation message and keeps the submitted values
- **Modify:** `templates/profile.html`
  - Add an "Add expense" link to `url_for('add_expense')` in the user card
  - Show "Expense added." when `added=1` is in the URL

## Files to change
- `app.py` — replace the stub with the `GET`/`POST` route, add a validation
  helper, set `SESSION_COOKIE_SAMESITE = "Lax"`, pass the success flag to the
  profile template
- `database/db.py` — add `CATEGORIES` and
  `create_expense(user_id, amount, category, date, description)`
- `templates/profile.html` — as above
- `static/css/profile.css` — styles for the "Add expense" link and the success
  message, including the narrow screen layout
- `CLAUDE.md` — mark `GET, POST /expenses/add` as implemented in the route table

## Files to create
- `templates/add_expense.html`
- `tests/test_add_expense.py` — tests for the definition of done

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles and no JavaScript
- Reuse the existing form classes in `static/css/style.css` (`auth-section`,
  `auth-card`, `form-group`, `form-input`, `btn-submit`, `auth-error`)
- The insert lives in `database/db.py`, never in the route
- Take `user_id` from the session only, never from the form
- If the session's user no longer exists, clear the session and redirect to
  `/login`, as `/profile` does
- Categories are exactly: Food, Transport, Bills, Health, Entertainment,
  Shopping, Other. `CATEGORIES` is the single source for both the select and the
  validation
- Validate on the server, whatever the browser checks. Put the validation in a
  helper so the route stays small
- Redirect after a successful `POST`, so a refresh cannot save the expense twice
- Invalid input re-renders the form with status 200 and saves nothing
- Display amounts with ₹ and Indian digit grouping (`format_inr`)
- Do not implement the edit or delete stubs

## Validation
| Field | Rule | Message |
|---|---|---|
| amount, category, date | required | "Amount, category and date are required." |
| amount | digits with at most 2 decimal places, above 0 and at most 1,00,00,000 | "Enter an amount between ₹0.01 and ₹1,00,00,000, with at most 2 decimal places." |
| category | one of `CATEGORIES` | "Choose a category from the list." |
| date | a real date, stored as `YYYY-MM-DD`; past and future dates are both allowed | "Enter a valid date." |
| description | trimmed, at most 200 characters; empty is stored as `NULL` | "Description must be 200 characters or fewer." |

Values such as `nan`, `inf` and `1e9` must be rejected.

## Definition of done
Checked on a freshly seeded database, signed in as `demo@spendly.com` /
`demo123`.

- [ ] `/expenses/add` shows the form, with today's date filled in and the seven
      categories listed
- [ ] The profile page has an "Add expense" link that opens the form
- [ ] Adding ₹100.50, Food, today, "Lunch" returns to the profile page with
      "Expense added.", 9 transactions and a total of ₹446.74
- [ ] The new expense appears in the transaction list and the Food breakdown
- [ ] Refreshing the page after saving does not add a second copy
- [ ] An expense with no description saves and shows "—"
- [ ] Each invalid input in the validation table shows its message, keeps the
      typed values and saves nothing
- [ ] "Cancel" returns to the profile page without saving
- [ ] Another user does not see the new expense
- [ ] Opening or submitting the form while signed out redirects to `/login`
- [ ] The form is usable at a mobile width
- [ ] `pytest` passes
