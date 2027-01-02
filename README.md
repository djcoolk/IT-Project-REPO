# Wellness Whisper

A Django web application for mental-wellbeing support. Users can track their
mood, book sessions with counsellors and chat with an AI support bot, while
counsellors manage their availability and bookings.

**Video calls are not wired up yet** (Agora is tabled for a later stage).

- Detailed walkthrough of how everything works: [DOCUMENTATION.md](DOCUMENTATION.md)
- Server/deployment guide (Gunicorn + nginx + HTTPS): [DEPLOYMENT.md](DEPLOYMENT.md)

## Features

- **Accounts & roles:** custom email-based user model with `user` and
  `counsellor` roles, multi-step registration, login streaks and password reset.
- **Mood tracking:** users record a mood (1–5) once per morning, afternoon and
  evening; the current week is shown as a colour grid.
- **Counsellors:** set availability slots, view pending bookings, cancel or
  rebook sessions from a dashboard; booked slots cannot be edited.
- **Bookings:** users browse counsellors, book an available slot, view upcoming
  bookings, reschedule or cancel.
- **Profile settings:** edit name, email, location, bio and profile picture.
- **AI chatbot:** supports any OpenAI-compatible provider. Discovers models
  automatically from a local runtime (Ollama by default) and/or Groq, lets the
  user pick a model or use **Auto (local first)**, remembers history per
  session, and logs the model used for signed-in users.
- **Admin:** Django admin at `/admin/`.
- **Video call (tabled):** `/video/` page exists; Agora credentials/token flow
  is not configured yet.

## Tech stack

- Python 3.12, Django 5.0, SQLite
- Bootstrap 5 and server-rendered templates
- `requests` for OpenAI-compatible chatbot HTTP calls
- Gunicorn + systemd + nginx templates for a Linux server (see `deploy/` and
  `DEPLOYMENT.md`)

## Quick start (local)

Prerequisites: Python 3.12 (or `uv`) and Git.

```bash
git clone https://github.com/djcoolk/IT-Project-REPO.git
cd IT-Project-REPO

# Virtual environment (uv shown; plain python -m venv also works)
uv venv --python 3.12 .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# Dependencies
uv pip install -r Requirements.txt

# Local configuration (defaults work as-is)
cp .env.example .env

# Database (SQLite; roles are seeded by migration)
cd myproject
python manage.py migrate

# Optional: demo accounts and sample availability/bookings/moods
python manage.py seed_dummy_data

# Optional: admin account
python manage.py createsuperuser

# Run
python manage.py runserver
```

Open http://127.0.0.1:8000/. You can sign up via **Sign Up** (tick
"Register as a Counsellor" for counsellor accounts) or use the demo accounts
created by `seed_dummy_data` (all use password `password123`):

| Role | Emails |
|---|---|
| Users | `alice@example.com`, `bob@example.com`, `chloe@example.com`, `daniel@example.com`, `esi@example.com` |
| Counsellors | `ama@example.com`, `kofi@example.com`, `yaa@example.com` |

### Tests

```bash
cd myproject
python manage.py test myapp
```

### Chatbot setup

The chatbot reads provider settings from `.env` (see `.env.example`). With no
extra setup it tries a local OpenAI-compatible server at
`http://127.0.0.1:11434/v1` (Ollama default). To use a local model:

```bash
ollama pull llama3.2
```

To also use Groq, set `GROQ_API_KEY` in `.env` (free key from
https://console.groq.com). Other runtimes (LM Studio, llama.cpp server, LocalAI,
vLLM) work by pointing `CHATBOT_LOCAL_URL` at their `/v1` endpoint. Models are
discovered automatically and listed in the chat page dropdown. See
[DOCUMENTATION.md](DOCUMENTATION.md#chatbot) for details.

## Project layout

```
IT-Project-REPO/
├── .env.example              # sample environment configuration
├── Requirements.txt
├── README.md
├── DOCUMENTATION.md          # detailed how-it-works guide
├── DEPLOYMENT.md             # server setup guide (Gunicorn + nginx + HTTPS)
├── deploy/                   # gunicorn.service and nginx.conf templates
└── myproject/
    ├── manage.py
    ├── myproject/            # Django project settings and root URLs
    └── myapp/                # main application
        ├── migrations/       # schema + seeded roles
        ├── management/commands/  # seed_dummy_data command
        ├── templatetags/     # custom template filters
        ├── templates/        # app HTML templates
        └── static/           # CSS, JS, images, Bootstrap
```

## Notes

- `.env` is gitignored; never commit real secrets. Copy `.env.example` to start.
- Emails (including password-reset links) print to the server console while
  `EMAIL_BACKEND` is the console backend. Configure Gmail SMTP (or another
  provider) in `.env` to send real email.
- Profile pictures are stored under `myproject/media/`.
- For production/server setup see [DEPLOYMENT.md](DEPLOYMENT.md) and the
  templates in `deploy/`.
