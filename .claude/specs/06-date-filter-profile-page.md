# Spec: Date Filter for Profile Page

## Overview
The profile page currently summarises every expense a user has ever recorded.
This step adds a date filter so a signed-in user can limit the page to a period:
a "From" date, a "To" date, or both. The summary stats, transaction list and
category breakdown all follow the chosen range, so the three always describe the
same set of expenses. The filter lives in the URL, so a filtered view survives a
refresh and can be bookmarked.

Quick options sit on the same row as the date fields: "All time",
"This month", "Last 3 months" and "Last 6 months".

## Depends on
- Step 1: Database setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 4: Profile page design (the four sections)
- Step 5: Backend connection (`database/queries.py` feeds the page)

## Routes
No new routes. One existing route gains optional query parameters:
- `GET /profile?from=YYYY-MM-DD&to=YYYY-MM-DD` — profile page limited to the
  date range — logged-in only

Both parameters are optional and both bounds are inclusive. With neither, the
page behaves as it does today.

## Database changes
No database changes. `expenses.date` in `database/db.py` is `TEXT` in
`YYYY-MM-DD` form, which compares correctly as a string.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter form between the user card and the summary stats: `method="get"`,
    `action="{{ url_for('profile') }}"`, two labelled `<input type="date">`
    fields named `from` and `to`, and an "Apply" button
  - Before the fields, on the same row, add the quick options as plain links that set `from` and
    `to`. Mark the one matching the applied range with `aria-current`
  - Keep the applied dates filled in
  - Show a "Clear" link to `url_for('profile')` when a filter is applied
  - Show the validation message when the input is rejected
  - Table heading: "Recent transactions" without a filter, "Transactions" with one
  - Empty states read "No expenses in this date range." when a filter is applied,
    and stay "No expenses yet." otherwise

## Files to change
- `app.py` — read and validate `from` and `to`, pass them to the queries and
  the template
- `database/queries.py` — add optional `date_from=None` and `date_to=None` to
  `get_summary_stats`, `get_recent_transactions`, `get_category_breakdown` and
  the shared `_category_totals`
- `templates/profile.html` — as above
- `static/css/profile.css` — styles for the filter form, including the narrow
  screen layout
- `CLAUDE.md` — update the `/profile` row in the route table

## Files to create
- `tests/test_date_filter.py` — tests for the definition of done

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles, and no JavaScript: a plain GET form is enough
- All SQL stays in `database/queries.py`
- Express optional bounds in fixed SQL, such as
  `AND (? IS NULL OR date >= ?)`. Never build the query with f-strings or
  string concatenation of values
- New query arguments default to `None`, so existing callers and tests keep
  working
- Always filter by `user_id` as well as by date
- Parse dates with `date.fromisoformat()` and pass the normalised
  `.isoformat()` result to the queries, never the raw string
- Put the parsing and validation in a helper in `app.py` so `profile()` stays
  small
- Invalid input never causes an error page:
  - An empty value means that bound is not set
  - An unreadable date shows "Enter a valid date." and the page is unfiltered
  - `from` later than `to` shows "The start date must be on or before the end
    date." and the page is unfiltered
- Without a filter the table shows the 10 newest expenses, as now. With a filter
  it shows every expense in the range, so the table matches the transaction count
- The user info card is never filtered
- Amounts display with ₹ and Indian digit grouping (`format_inr`)

## Quick options
| Option | From | To |
|---|---|---|
| All time | none | none |
| This month | first day of the month | last day of the month |
| Last 3 months | same day 3 months ago | today |
| Last 6 months | same day 6 months ago | today |

A day that does not exist in the earlier month becomes its last day.

## Definition of done
Checked on a freshly seeded database, signed in as `demo@spendly.com` /
`demo123`. Days refer to the month in which the database was seeded.

- [ ] `/profile` with no parameters shows 8 transactions and ₹346.24
- [ ] From day 3 to day 5 shows 3 transactions, ₹180.00, top category "Bills",
      and only Bills, Health and Entertainment in the breakdown
- [ ] The breakdown percentages add up to 100 for a filtered view
- [ ] From day 7 with no "To" date shows 2 transactions and ₹40.74
- [ ] To day 2 with no "From" date shows 2 transactions and ₹65.50
- [ ] The same day in both fields shows only that day's expenses
- [ ] A range with no expenses shows ₹0.00, 0 transactions, top category "—" and
      "No expenses in this date range."
- [ ] `from` later than `to` shows the message and the unfiltered data
- [ ] `/profile?from=abc` shows the message and the unfiltered data, with status 200
- [ ] After applying, both date fields still show the chosen dates
- [ ] "Clear" returns to the unfiltered page
- [ ] A filtered view with more than 10 expenses lists all of them
- [ ] Another user's expenses never appear in any filtered view
- [ ] `/profile?from=...` while signed out redirects to `/login`
- [ ] The filter form is usable at a mobile width
- [ ] Each quick option shows the expenses in its range and is highlighted
- [ ] `pytest` passes
