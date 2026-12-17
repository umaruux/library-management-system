# Library Management System

A lightweight web application for managing a small library’s catalog, members, and book lending workflow.

Built with Flask and SQLite, it provides a clean admin dashboard for day-to-day operations (catalog management, issuing/returning books, tracking availability) and a member portal for viewing borrowed books and loan history.

## Features

- **Authentication & roles** — Secure sign-up/login with hashed passwords and session-based auth. Two roles: **Admin** and **Member**.
- **Book catalog** — Create, update, delete, and search books by title/author/ISBN; organize by category; track total vs. available copies.
- **Lending workflow** — Issue books to members with due dates, mark returns, and automatically maintain inventory counts.
- **Dashboards** — Admin overview (inventory, members, active/overdue loans, recent activity) and a member view (current loans & history).
- **Relational data model** — SQLite schema with foreign keys, constraints, and indexes for consistent records.

## Tech Stack

- **Backend:** Python, Flask
- **Database:** SQLite (relational schema, foreign keys)
- **Frontend:** HTML, CSS, Jinja2 templates
- **Server (production):** Gunicorn

## Project Structure

```text
.
├── app.py               # Application factory/routes, DB schema & initialization
├── requirements.txt     # Python dependencies
├── Procfile             # Production process definition
├── .env.example         # Environment variable template
├── static/
│   └── style.css        # Styles
└── templates/           # Jinja2 HTML templates
```

## Getting Started

### Prerequisites
- Python 3.10+ 

### Local setup

```bash
git clone <your-repo-url>.git
cd library-management-system

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # optional: set SECRET_KEY

python app.py
```

Open http://localhost:5000 in your browser.

## Default Demo Accounts

The app seeds demo accounts on first run (for local testing):

| Role  | Email                | Password  |
|-------|----------------------|-----------|
| Admin | admin@library.com    | admin123  |
| User  | user@library.com     | user123   |

> For a real deployment, change/remove demo credentials and set a strong `SECRET_KEY`.

## Deployment

The app is ready to deploy behind Gunicorn and respects the `PORT` environment variable.

**Start command**
```bash
gunicorn app:app
```

**Environment variables**
- `SECRET_KEY` — secret key for session signing (required in production)
- `PORT` — port to bind (provided by most platforms)
- `FLASK_DEBUG` — set to `1` for local debug only

### Render (example)
1. Push this repository to GitHub.
2. Create a new Web Service on Render and connect the repo.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Add `SECRET_KEY` as an environment variable.
6. For persistent SQLite storage, attach a persistent disk; for multi-instance production use, migrate to PostgreSQL.

## Data Model

- `users` — members/admins (name, email, password hash, role)
- `categories` — book categories
- `books` — catalog items (category, ISBN, total/available copies)
- `loans` — lending records (user, book, issue/due/return dates, status)

## License

This project is available under the MIT License. See `LICENSE`.
