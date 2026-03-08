# MoneyJar

A self-hosted personal finance tracker. Single Python file, single SQLite database, no cloud required.

## Features

- **Forecast** -- Balance projection chart (3M / 6M / 1Y / 2Y), savings rate, runway estimate, and upcoming transactions
- **Categories** -- Income sources and expense categories with monthly breakdowns
- **Cards** -- Credit card tracking with statement cycles and due dates
- **Investments** -- Portfolio overview with gain/loss, dividend yield, and allocation chart
- **Scenarios** -- What-if analysis (job loss, new expense, etc.) with side-by-side projections
- **Projections** -- Month-by-month cashflow table for up to 24 months
- **Events** -- One-time future income or expenses (bonus, holiday, large purchase)
- **Goals** -- Savings goal tracking with progress bars
- **Export / Import** -- Full JSON backup and restore

## Quick Start

```bash
pip install flask
python app.py
```

Open [http://localhost:5050](http://localhost:5050) in your browser. A sample dataset is created automatically on first run.

## Project Structure

```
moneyjar/
  app.py              Flask backend + SQLite API
  templates/
    index.html        React frontend (single file, no build step)
  moneyjar.db         Created automatically on first run
  requirements.txt
  LICENSE
  README.md
```

## How It Works

The backend is a single Flask file (`app.py`) that serves a REST API and the frontend HTML. The frontend is a React app transpiled in the browser via Babel standalone -- no Node.js, no bundler, no build step.

All data is stored in `moneyjar.db` (SQLite). You own your data and can back it up by copying the file or using the built-in JSON export.

## Data Model

| Table | Description |
|---|---|
| `accounts` | Bank accounts, savings, property, super |
| `categories` | Income and expense categories |
| `scheduled_transactions` | Recurring income and expenses |
| `actual_transactions` | Recorded past transactions |
| `investments` | Portfolio holdings |
| `events` | One-time future events |
| `cards` | Credit cards |
| `goals` | Savings goals |
| `scenarios` | What-if scenarios |
| `settings` | App configuration |

## Backup and Restore

**Export:** Click **Export JSON** in the bottom bar, or visit `/api/export` directly.

**Import:** Click **Import JSON** and select a previously exported file.

**Manual:** Copy `moneyjar.db` to back up the raw database.

## Configuration

The app runs on port **5050** by default. To change it, edit the `app.run()` call at the bottom of `app.py`.

To start fresh, delete `moneyjar.db` and restart the app. A new database with sample data will be created.

## Requirements

- Python 3.9+
- Flask 3.0+

No other dependencies. The frontend loads React, Babel, and Recharts from CDN on first page load.

## License

[MIT](LICENSE)
