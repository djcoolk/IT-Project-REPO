# Wellness Whisper — How It Works

This document explains the architecture, data model, features and configuration
of the project. For setup steps see [README.md](README.md); for server
deployment see [DEPLOYMENT.md](DEPLOYMENT.md).

## 1. Overview

Wellness Whisper is a Django 5 server-rendered web app using SQLite and
Bootstrap 5. It supports two user roles:

- **User (role id 1):** tracks mood, browses counsellors, books and manages
  sessions, and uses the chatbot.
- **Counsellor (role id 2):** manages availability slots and handles bookings
  from a dashboard.

A shared chatbot uses OpenAI-compatible HTTP APIs so it can switch between
local models and cloud providers. The video-call page exists but is **tabled**
and not functional yet.

### Request lifecycle

1. `manage.py` loads `myproject/settings.py`, which loads the repository-root
   `.env` via `python-dotenv`.
2. `myproject/urls.py` routes to `myapp/urls.py`.
3. Views in `myapp/views.py` query models through the Django ORM and render
   templates extending `templates/main.html` (which includes
   `templates/navbar.html` and provides `extra_css`/`extra_js` blocks).
4. `myapp/context_processors.py` adds `user` to every template context.

Role checks live in `myapp.is_counsellor(user)` and in view guards.
`@login_required` redirects anonymous users to `/login/?next=...`.

## 2. Data model

Defined in `myapp/models.py`. The primary tables used by the running app:

| Model | Table | Purpose |
|---|---|---|
| `Role` | `roles` | `role_id=1` user, `role_id=2` counsellor (seeded by data migration `0002_seed_roles`). |
| `User` | `myapp_user` | Custom `AbstractBaseUser`; logs in with **email** (`USERNAME_FIELD='email'`). Profile picture, bio, location, `login_streak`, role FK. Managed by `MyUserManager` (`create_user`, `create_superuser`). |
| `CounsellorProfile` | `counsellor_profiles` | One-to-one with a counsellor `User`; specialization, qualification, experience years, bio. Reverse relation: `user.counsellorprofile`. |
| `CounsellorAvailability` | `counsellor_availabilities` | Slot: counsellor FK (related name `availability`), date, start time, duration, `is_available`. PK is named `availability`. |
| `Booking` | `bookings` | Links user and availability slot; `date` mirrors the slot date; `status` (`pending` or `canceled`). |
| `MoodTracking` | `mood_tracking` | User's mood 1–5 with a timestamp. |
| `ChatbotLog` | `chatbot_logs` | Stores each successful logged-in chatbot exchange plus `model_used`. |

Other tables from the original coursework schema (sessions, chat logs, call
logs, notifications, payment history, subscriptions) remain in the database and
admin so no coursework model is lost, but they are not used by any active
feature.

### Migrations

- `0001_initial` — base schema.
- `0002_seed_roles` — inserts roles 1 and 2.
- `0003_alter_user_profile_picture` — removes the dummy `default.png` default
  and clears existing placeholder values.
- `0004_alter_booking_date_alter_booking_status` — `Booking.date` becomes a
  `DateField`; default status `pending`.
- `0005_chatbotlog_model_used` — records which provider/model answered a chat.

## 3. URL map

| URL | View | Access | Purpose |
|---|---|---|---|
| `/`, `/home/` | `home` | login | Mood page for users; counsellors redirect to `/counsellor-home/`. |
| `/login/`, `/logout/` | `login`, `logout_view` | public / login | Email login with safe `next` redirect; logout. |
| `/register/` | `register` | public | Multi-step registration (`?step=1..4, complete`). |
| `/professionals/` | `professionals` | login | List counsellors and their upcoming slots. |
| `/book-session/<counsellor_id>/` | `book_session` | login | Show and book an available slot. |
| `/view-bookings/` | `view_bookings` | login | List, filter, sort and cancel the user's pending bookings. |
| `/user_rebook/<booking_id>/` | `user_rebook` | login | Reschedule a booking to another available slot. |
| `/counsellor-home/` | `counsellor_home` | counsellor | Counsellor profile, slots and pending bookings. |
| `/set-availability/` | `set_availability` | counsellor | Add an availability slot. |
| `/edit_availability/<availability_id>/` | `edit_availability` | counsellor | Edit an unbooked slot. |
| `/counsellor/rebook/<booking_id>/` | `counsellor_rebook` | counsellor | Move a booking to another slot. |
| `/counsellor/cancel_booking/<booking_id>/` | `counsellor_cancel_booking` | counsellor (POST) | Cancel a booking and release its slot. |
| `/details/` | `user_details` | login | Edit profile fields and picture. |
| `/chatbot/` | `chatbot_page` | public | Chat UI with model selector and saved history. |
| `/chatbot/models/` | `chatbot_models` | public | JSON list of discovered models (`?refresh=1` bypasses cache). |
| `/chatbot_response/` | `chatbot_response` | public (POST JSON) | Send a message and get a reply. |
| `/video/` | `video_call` | login | Tabled Agora video page. |
| `/password_reset/`, `/password_reset_done/`, `/reset/<uid>/<token>/`, `/reset/done/` | Django auth views | public | Password reset flow. |
| `/admin/` | Django admin | staff | Manage all registered models. |

## 4. Feature walkthroughs

### Registration, login and streaks

- **Multi-step registration** keeps partial data in the session:
  1. email, password + confirmation, "Register as a Counsellor" checkbox;
  2. first and last name;
  3. optional location and bio;
  4. counsellor-only details (specialization, qualification, experience, bio);
  5. `?step=complete` creates the `User`, assigns role 1 or 2, creates the
     `CounsellorProfile` for counsellors, and logs the user in.
- The password is hashed with `make_password` at step 1 so the plaintext never
  lives in the session; step views redirect back to step 1 if the required
  session data is missing. Profile pictures are added later in profile settings.
- **Login** authenticates via Django's `ModelBackend` (custom user model uses
  email). A safe `next` parameter is honoured after login, otherwise the user
  goes to `/home/` (counsellors redirect to their dashboard).
- **Login streak:** `streak_counter(user)` in `myapp/utils.py` is called
  *before* `auth_login` (because login updates `last_login`). Using local dates:
  - same day → unchanged;
  - previous day → increment;
  - older or never → reset to 1.
  Registration also calls it, so new accounts start at 1.
- **Password reset** uses Django's built-in views with custom templates that
  display field errors. Emails go to the console in development or SMTP if
  configured in `.env`.
- **Role guards:** non-counsellors are redirected home from counsellor routes;
  counsellors visiting `/home/` are redirected to `/counsellor-home/`.
  Counsellor views also tolerate a missing `CounsellorProfile` safely.

### Profile settings

`/details/` uses `SaveUserDetails` (a `ModelForm` for name, email, location,
bio and profile picture). Validation errors (e.g. duplicate email) are shown
next to each field. The template previews a newly chosen image with JavaScript
before upload. A missing picture falls back to
`static/images/default-profile.png`.

### Mood tracking

- Users choose a mood from 1 (low) to 5 (high) on `/home/`.
- The day is split into fixed **local-time** periods defined in
  `myapp/utils.py`: morning 00:00–11:59, afternoon 12:00–16:59, evening
  17:00–23:59.
- `mood_period_bounds(now)` returns the aware datetime range for the current
  period. Posting is rejected unless the value is an integer 1–5, and only one
  entry per user per period is allowed (checked with a timestamp range, not an
  hour-offset heuristic).
- The weekly grid queries the current week (Monday–today), converts each
  timestamp with `timezone.localtime`, and maps it to the correct weekday and
  period/colour.

### Counsellor availability

- `counsellor_availability_form` restricts start times to 09:00, 12:00, 15:00
  and 18:00 and durations to 30 minutes–3 hours. Past dates are rejected.
- Adding a slot checks for an existing slot at the same counsellor/date/time.
  Editing checks the same (excluding the slot being edited).
- Booked slots (`is_available=False`) cannot be edited from the dashboard; the
  slot is released when its booking is cancelled or moved.
- `professionals` only lists slots with `date >= today` via a `Prefetch` of
  each counsellor's `upcoming_availability`.
- Template filters display times as `HH:MM` (`|time:"H:i"`) and durations in
  words (`|format_duration`, e.g. "1 hour 30 minutes").

### Booking lifecycle

All state changes that touch slots and bookings run inside
`transaction.atomic()` with `select_for_update()` on the booking/slot rows to
avoid double-booking.

- **Book:** `book_session` accepts only a slot belonging to the chosen
  counsellor, marked available, and dated today or later. It creates a
  `Booking` with `date = slot.date`, status `pending`, marks the slot
  unavailable, and redirects to `/view-bookings/`.
- **View/cancel (user):** `/view-bookings/` lists the user's `pending`
  bookings with optional `counsellor_id` filter and `sort_by=asc|desc`; the
  selected filter/sort is preserved. Cancelling sets status `canceled` and
  reopens the slot.
- **Reschedule (user):** only available future slots of the same counsellor are
  offered, excluding the current slot. On submit the old slot reopens, the
  booking moves to the new slot and its `date` updates. Other users' slots or
  unavailable slots are rejected.
- **Counsellor dashboard:** shows pending bookings for the counsellor with
  Cancel (POST form) and Rebook links. Rebooking follows the same slot-swap
  logic for that counsellor; cancellation only applies to pending bookings.

### Chatbot

`myapp/chatbot.py` is a small provider layer over OpenAI-compatible APIs. Both
Ollama/LM Studio/llama.cpp servers and Groq expose `/models` and
`/chat/completions`, so one driver covers all of them.

- **Configuration (env):**
  - `CHATBOT_LOCAL_URL` (default `http://127.0.0.1:11434/v1`),
    `CHATBOT_LOCAL_TIMEOUT` (default 120s).
  - `CHATBOT_GROQ_URL` (default `https://api.groq.com/openai/v1`),
    `CHATBOT_GROQ_TIMEOUT` (default 20s), `GROQ_API_KEY` (blank disables Groq).
- **Discovery:** `discover_models()` calls each provider's `/models` endpoint
  (`GET`) with a short timeout and caches the result for 20 seconds. A cloud
  provider without a key is skipped; an unreachable local runtime returns no
  models rather than erroring. Non-chat models (whisper/tts/orpheus/embedding/
  moderation/guard) are filtered out. Model ids are `provider::model`, e.g.
  `local::llama3.2:latest`.
- **Selection:** `/chatbot/` renders an **Auto (local first)** option plus the
  discovered models grouped by provider. A refresh button calls
  `/chatbot/models/?refresh=1`. The chosen id is stored in the session; if it
  disappears it falls back to Auto.
- **Replying:** `/chatbot_response/` accepts JSON
  `{"message": "...", "model": "auto" | "provider::model"}`. The server validates
  the message and model id (the browser never sends URLs or keys), builds a
  message list from a supportive system prompt plus the last 10 exchanges, and
  calls the provider. Auto tries local models first, then cloud, falling back if
  a provider errors or times out. If nothing replies, the UI gets a friendly
  "no model available" message.
- **History and logs:** conversation pairs are kept in
  `request.session['conversation_history']` and re-rendered on page load.
  Successful replies for authenticated users are saved to `ChatbotLog` with the
  selected model id; anonymous users can chat without a log row.
- The chat UI shows a "Thinking…" bubble and disables Send while waiting.

### Admin

Standard Django admin at `/admin/`. All models in `myapp/models.py` are
registered, including the unused coursework tables. Create an admin with
`python manage.py createsuperuser`.

## 5. Demo data seeder

`python manage.py seed_dummy_data` (inside `myproject/`) populates a local
database with safe, repeatable demo data:

- 5 regular users (`alice`, `bob`, `chloe`, `daniel`, `esi` @example.com) and
  3 counsellors (`ama`, `kofi`, `yaa` @example.com) with profiles; all use
  password `password123`.
- 4 future 1-hour slots per counsellor (09:00, 12:00, 15:00, 18:00).
- 5 pending bookings across the users and counsellors; booked slots become
  unavailable while the rest stay open.
- 50 mood entries for the 5 regular users over the previous five days (today is
  left open for manual mood tracking).

Emails are the keys for accounts, and slots/bookings/moods are deterministic,
so rerunning on the same day does not duplicate data. Running on a later day
adds a new set of future-dated demo entries.

## 6. Configuration (`.env`)

Copy `.env.example` to `.env`. Main variables:

| Variable | Default | Notes |
|---|---|---|
| `DJANGO_SECRET_KEY` | dev placeholder | Use a long random value in production. |
| `DJANGO_DEBUG` | `True` | Set `False` on a server. |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated hosts. |
| `CSRF_TRUSTED_ORIGINS` | empty | e.g. `https://your-domain.example`. |
| `DJANGO_HTTPS` | `False` | Enables HTTPS redirect, secure cookies and HSTS. Only enable when TLS works. |
| `DJANGO_DB_PATH` | `db.sqlite3` | Relative to `myproject/` (where `manage.py` lives). |
| `EMAIL_BACKEND` / SMTP vars | console backend | Set SMTP values for real email. |
| `CHATBOT_*`, `GROQ_API_KEY` | see above | Chatbot providers/models. |

## 7. Testing and QA

- Run tests with `python manage.py test myapp` from `myproject/`.
- The suite (51 tests) covers registration and role redirects, login streaks,
  mood periods and validation, profile validation/pictures, the full booking
  lifecycle (user and counsellor, permissions, slot state), password reset,
  chatbot discovery/fallback/logging/history, and the demo seeder.
- `python manage.py check` should be clean; with production env values,
  `python manage.py check --deploy` is also clean.

## 8. Server readiness

`deploy/gunicorn.service`, `deploy/nginx.conf` and `DEPLOYMENT.md` describe a
Gunicorn + systemd + nginx setup with separate `/static/` and `/media/`
handling, HTTPS via certbot and a local pre-flight check. No cloud resources are
provisioned by the project.

## 9. Current scope and tabled items

- **Video calls:** `/video/` and `video_call.html` exist with an Agora script,
  but the token/credentials handling is incomplete; this feature is tabled
  until Agora is configured. Camera/mic also require HTTPS outside localhost.
- **Payments, subscriptions and notifications:** their tables remain in the
  schema/admin but no UI or workflows exist; they are outside current scope.
- **Chatbot:** requires either a running local OpenAI-compatible runtime or a
  Groq API key; without either the page loads but replies "no model available".
