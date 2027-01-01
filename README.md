# Wellness Whisper

A Django web application for mental-wellbeing support. Users can track their
mood, browse counsellors and book sessions, while counsellors manage their
availability and bookings. The app also includes an AI chatbot page and a
video-call page (both currently under development).

## How it works

- **Django 5** with server-rendered templates (Bootstrap 5 for styling) and
  **SQLite** as the database.
- **Custom user model** (`myapp.User`) identified by email. Each user has a
  `Role`: `user` (role id 1) or `counsellor` (role id 2). Roles are seeded by a
  data migration.
- **Registration** is a short multi-step flow (`/register/?step=...`) that
  creates either a regular user or a counsellor (with a `CounsellorProfile`).
- **Home / mood tracking** (`/home/`): users record their mood (1–5) once per
  morning, afternoon, and evening; the current week is shown as a coloured grid.
- **Counsellors** set availability slots (`/set-availability/`), view pending
  bookings, and can cancel or rebook them from their dashboard.
- **Booking** (`/professionals/` → `/book-session/<id>/`): users book an
  available slot, view upcoming bookings (`/view-bookings/`), and cancel or
  reschedule them.
- **Profile settings** (`/details/`): edit name, email, location, bio and
  profile picture.
- **Password reset**: standard Django reset flow; in development emails are
  printed to the terminal (console backend).
- **Chatbot** (`/chatbot/`): page and endpoint exist, but the AI backend
  (Ollama + LangChain) is not wired up yet; it returns "temporarily unavailable".
- **Video call** (`/video/`): Agora-based page; credentials/token flow is not
  configured yet.
- **Admin**: Django admin at `/admin/`.

## Project layout

```
IT-Project-REPO/
├── .env.example          # sample environment configuration
├── Requirements.txt
└── myproject/
    ├── manage.py
    ├── myproject/        # Django project settings and root URLs
    └── myapp/            # main app: models, views, forms, templates, static
        ├── migrations/   # schema + seeded roles
        ├── templates/    # HTML templates
        └── static/       # CSS, JS, images, Bootstrap
```

## How to run locally

Prerequisites: Python 3.12 (the repo uses `uv`, but any Python 3.12 works) and
Git.

```bash
# 1. Get the code
git clone https://github.com/djcoolk/IT-Project-REPO.git
cd IT-Project-REPO

# 2. Create a virtual environment with Python 3.12
uv venv --python 3.12 .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. Install dependencies
uv pip install -r Requirements.txt
# (or: pip install -r Requirements.txt)

# 4. Create your local environment file
cp .env.example .env               # default dev values work as-is

# 5. Set up the database (SQLite; roles are seeded automatically)
cd myproject
python manage.py migrate

# 6. Optional: create an admin account
python manage.py createsuperuser

# 7. Run the development server
python manage.py runserver
```

Open http://127.0.0.1:8000/ in your browser. New accounts can be created via
the **Sign Up** page; counsellor accounts select "Register as a Counsellor".

### Run tests

```bash
cd myproject
python manage.py test myapp
```

### Notes

- `.env` is gitignored; never commit real secrets. Copy `.env.example` to start.
- Emails (including password-reset links) print to the server console while
  `EMAIL_BACKEND` is the console backend. Configure Gmail SMTP (or another
  provider) in `.env` to send real email.
- Profile pictures are stored under `myproject/media/`.
- For a server setup (Gunicorn + systemd + nginx, `DEBUG=False`, HTTPS flags,
  static/media handling), see [DEPLOYMENT.md](DEPLOYMENT.md) and the templates in
  `deploy/`.
