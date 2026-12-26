# Kata Gayo

Kata Gayo (कता गयो, "where did it go?") is a personal expense tracker for people who spend in Nepali rupees. You record what you spent, and the app shows where the money went. It is built with Flask and SQLite, and you can run it on your own computer or deploy it to Railway.

**Live demo:** https://web-production-659bce59.up.railway.app

The demo is for trying the app out. Accounts and expenses saved there are erased when it is redeployed or restarted, so do not enter real records.

## What you can do

**Keep an account.** Register with your name, email and a password of at least 8 characters. Passwords are stored hashed, and each user sees only their own expenses.

**Record expenses.** Each one has an amount, a category, a date and an optional description of up to 200 characters. Amounts can be from रू0.01 to रू1,00,00,000, with up to 2 decimal places. The categories are Food, Transport, Bills, Health, Entertainment, Shopping and Other.

**Fix mistakes.** Edit any expense, or delete it after checking the details on a confirmation page. Deleting is permanent.

**See your spending.** The profile page shows your total spent, number of transactions and top category, with each category's share of the total. It lists your 10 most recent transactions.

**Filter by date.** Choose this month, the last 3 or 6 months, or your own start and end dates. The totals and breakdown follow the filter, and every matching transaction is listed.

Amounts use lakh and crore grouping, for example रू12,34,567.00.

## Getting started

You need Python 3.10 or newer.

```bash
git clone https://github.com/ajayanta/Kata-Gayo.git
cd Kata-Gayo
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5001, choose to register, then sign in and add your first expense.

The first run creates the database file, `expense_tracker.db`, in the project folder. To back up your records, copy that file. To start over, stop the app and delete it.

## Configuration

Set the `SECRET_KEY` environment variable to a long random string to stay signed in when the app restarts. Without it, a new key is generated at each start.

`python app.py` starts Flask in debug mode. Use it for local development, and do not expose it to the internet.

## Deploying to Railway

The `Procfile` starts the app with `flask run`, with debug mode off. With the [Railway CLI](https://docs.railway.com/cli) installed, run these from the project folder:

```bash
railway login
railway init                  # create a project
railway add --service web     # create a service
railway variable set SECRET_KEY=<long-random-string> --service web
railway variable set TZ=Asia/Kathmandu --service web
railway up --service web      # upload and deploy
railway domain --service web  # get a public URL
```

To ship later changes, run `railway up --service web` again.

This setup suits a demo. The database is stored inside the container, so each new deployment starts with only the seeded demo data. Keeping records would need a Railway volume and a configurable database path, which the app does not have yet. For real traffic, use a production server such as `gunicorn` in place of Flask's development server.

## Pages

| Address | What it does |
|---|---|
| `/` | Landing page |
| `/register`, `/login`, `/logout` | Account access |
| `/profile` | Summary, transactions and date filter |
| `/expenses/add` | Add an expense |
| `/expenses/<id>/edit` | Edit an expense |
| `/expenses/<id>/delete` | Confirm and delete an expense |
| `/terms`, `/privacy` | Terms and privacy policy |

## Tests

```bash
pytest
```

The tests cover the database helpers, accounts, the profile page, date filtering and adding, editing and deleting expenses. They run against temporary databases, so your records are not changed.

## Project layout

```
app.py              routes, validation and formatting
database/db.py      database setup and writes
database/queries.py read queries for pages
templates/          Jinja2 pages
static/css/         styles
static/js/          vanilla JavaScript
tests/              pytest suite
Procfile            start command for deployment
```
