# Spec: Delete Expense

## Overview
Signed-in users can add and edit expenses, but an entry made by mistake or twice
cannot be removed. This step replaces the `/expenses/<id>/delete` stub with a
confirmation page and the delete itself. Opening the link only shows the expense
and asks for confirmation; the row is removed when the user submits that form. A
user can only see and delete their own expenses. After deleting, the user lands
on the profile page, where the summary stats, transaction list and category
breakdown no longer include it. This is the last stub route on the roadmap.

## Depends on
- Step 1: Database setup (`expenses` table)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 5: Backend connection (the profile page reads from the database)
- Step 7: Add expense
- Step 8: Edit expense (`get_expense`, the ownership check, the actions column)

## Routes
No new paths. The existing stub becomes a real route:
- `GET /expenses/<int:id>/delete` — show the expense and ask for confirmation,
  without changing anything — logged-in only
- `POST /expenses/<int:id>/delete` — delete the expense, then redirect to
  `/profile?deleted=1` — logged-in only

A signed-out request with either method redirects to `/login`. An expense that
does not exist, or belongs to another user, returns 404 for both methods.

`GET /profile` gains an optional `deleted=1` parameter that shows the message
"Expense deleted."

## Database changes
No database changes. No table references `expenses`, so deleting a row affects
nothing else. The delete is permanent (no soft delete).

## Templates
- **Create:**
  - `templates/delete_expense.html` — extends `base.html`, titled "Delete
    expense". Shows the expense's amount, category, date and description, says
    the deletion cannot be undone, and has a "Delete expense" button in a `POST`
    form and a "Cancel" link to `url_for('profile')`
- **Modify:**
  - `templates/profile.html` — add a "Delete" link to
    `url_for('delete_expense', id=t.id)` beside "Edit" on each row, and show
    "Expense deleted." when `deleted=1` is in the URL

## Files to change
- `app.py` — replace the stub with the `GET`/`POST` route, pass the `deleted`
  flag to the profile template, and remove the "Placeholder routes" heading
- `database/db.py` — add `remove_expense(expense_id, user_id)`, returning `True`
  if a row was deleted
- `templates/profile.html` — as above
- `static/css/profile.css` — style the "Delete" link and fit both actions in the
  table and in the stacked row layout at narrow widths
- `CLAUDE.md` — mark `GET, POST /expenses/<id>/delete` as implemented in the
  route table

## Files to create
- `templates/delete_expense.html`
- `static/css/delete_expense.css` — only if the confirmation page needs styles
  that `style.css` does not already provide
- `tests/test_delete_expense.py` — tests for the definition of done

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles and no JavaScript (the confirmation is a page, not a
  `confirm()` dialog)
- A `GET` request never changes data
- The delete lives in `database/db.py`, never in the route. It is named
  `remove_expense` so that it does not clash with the `delete_expense` route
  function
- Both `get_expense` and `remove_expense` filter on `id` **and** `user_id`
- Take `user_id` from the session only, and the expense id from the URL only
- Use `abort(404)` for a missing expense, including when `remove_expense`
  deletes nothing
- If the session's user no longer exists, clear the session and redirect to
  `/login`, as `/expenses/add` does
- Amounts are shown in NPR with `format_inr` (`रू`), and dates with `format_date`
- A `NULL` description shows as "—"
- Redirect after a successful `POST`
- Use `url_for()` for every internal link and the form action

## Out of scope
- Undo, soft delete and bulk delete
- A delete button on the edit page
- Returning to the previous date filter after deleting

## Definition of done
Checked on a freshly seeded database, signed in as `demo@spendly.com` /
`demo123`.

- [ ] Every transaction on the profile page has a "Delete" link beside "Edit",
      including rows shown by a date filter
- [ ] "Delete" opens a confirmation page showing that expense's amount,
      category, date and description, and nothing is deleted yet
- [ ] Confirming the deletion of the रू120.00 electricity bill returns to the
      profile page with "Expense deleted.", 7 transactions, a total of रू226.24,
      "Food" as the top category and no "Bills" in the breakdown
- [ ] "Cancel" returns to the profile page with the expense still there
- [ ] Deleting every expense shows "No expenses yet.", a total of रू0.00 and "—"
      as the top category
- [ ] `/expenses/99999/delete` returns 404
- [ ] Submitting the deletion of an already deleted expense returns 404
- [ ] Another user gets 404 when opening or submitting the deletion of the demo
      user's expense, and the expense is still there
- [ ] Opening or submitting while signed out redirects to `/login` and deletes
      nothing
- [ ] Adding and editing expenses still work as before
- [ ] The transaction list and the confirmation page are usable at a mobile
      width
- [ ] `pytest` passes
