# Deployment Guide (Ubuntu + Gunicorn + nginx)

This guide prepares the app to run on a Linux server (for example an AWS EC2
instance). Nothing here has to be done to develop locally — see `README.md`
for local setup.

Example assumptions (adjust paths/user/domain to your server):

- Repo checked out at `/home/ubuntu/IT-Project-REPO`
- Linux user `ubuntu`
- Domain/subdomain pointing at the server: `your-domain.example`
- Ubuntu 24.04 with Python 3.12, nginx installed

## 1. Get the code and environment

```bash
git clone https://github.com/djcoolk/IT-Project-REPO.git
cd IT-Project-REPO

# Python 3.12 + virtualenv
curl -LsSf https://astral.sh/uv/install.sh | sh       # if uv is not installed
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -r Requirements.txt
```

## 2. Configure the server environment

```bash
cp .env.example .env
nano .env
```

Set at least:

```
DJANGO_SECRET_KEY=<long random string>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=your-domain.example,<server-public-ip>
CSRF_TRUSTED_ORIGINS=https://your-domain.example
DJANGO_HTTPS=True
DJANGO_DB_PATH=db.sqlite3

# Optional: real password-reset emails
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=you@gmail.com
EMAIL_HOST_PASSWORD=<gmail app password>
DEFAULT_FROM_EMAIL=Wellness Whisper <you@gmail.com>
```

Notes:

- Keep `.env` out of git (it is already ignored).
- `DJANGO_HTTPS=True` assumes TLS is configured at nginx (step 5): it enables
  secure cookies, HTTPS redirects and HSTS. While testing over plain HTTP,
  leave it `False` (browsers remember HSTS for the host they saw it on).
- `DJANGO_ALLOWED_HOSTS` must include the exact hostname/IP the browser uses.

## 3. Database and static files

```bash
cd myproject
mkdir -p media
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
cd ..
```

- SQLite database lives at `myproject/db.sqlite3` (back it up by copying it).
- `collectstatic` writes to `myproject/staticfiles/` (served by nginx).
- Uploaded profile pictures go to `myproject/media/` (served by nginx); create
  the directory first so nginx does not log missing-directory errors.

## 4. Gunicorn service (systemd)

```bash
sudo cp deploy/gunicorn.service /etc/systemd/system/wellness-whisper.service
# Edit the file if your paths/user differ from the assumptions above.
sudo systemctl daemon-reload
sudo systemctl enable --now wellness-whisper
sudo systemctl status wellness-whisper
```

Test locally on the server:

```bash
curl -I http://127.0.0.1:8000/login/
```

Logs: `journalctl -u wellness-whisper -f`.

## 5. nginx

```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/wellness-whisper
sudo nano /etc/nginx/sites-available/wellness-whisper   # set server_name + paths
sudo ln -s /etc/nginx/sites-available/wellness-whisper /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
```

Open `http://your-domain.example/` — the app should load.

### HTTPS (recommended; required for camera/video later)

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.example
```

Certbot updates the nginx config and sets up auto-renewal. Then ensure
`DJANGO_HTTPS=True` in `.env` and restart Gunicorn:

```bash
sudo systemctl restart wellness-whisper
```

## 6. Verify before deploy (local dry run, no cloud needed)

Run these from the repo root before provisioning a server. Shell environment
variables override values in `.env`, so this does not touch your dev config.

```bash
cd myproject
../.venv/bin/python manage.py collectstatic --noinput

# Production-style system checks (should print no issues)
DJANGO_DEBUG=False \
DJANGO_SECRET_KEY='replace-with-a-long-random-string-of-at-least-50-chars' \
DJANGO_ALLOWED_HOSTS=example.com \
CSRF_TRUSTED_ORIGINS=https://example.com \
DJANGO_HTTPS=True \
../.venv/bin/python manage.py check --deploy

# Gunicorn config + smoke test
../.venv/bin/gunicorn --check-config myproject.wsgi:application

DJANGO_DEBUG=False \
DJANGO_SECRET_KEY='replace-with-a-long-random-string-of-at-least-50-chars' \
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost \
DJANGO_HTTPS=True \
../.venv/bin/gunicorn --workers 2 --bind 127.0.0.1:8000 myproject.wsgi:application &
curl -I -H 'X-Forwarded-Proto: https' http://127.0.0.1:8000/login/   # 200 OK
curl -I http://127.0.0.1:8000/home/                                   # 302 to login
kill %1
```

Notes:

- `X-Forwarded-Proto: https` simulates nginx terminating TLS; without it,
  `DJANGO_HTTPS=True` redirects every request to HTTPS.
- Gunicorn itself does not serve `/static/` or `/media/`; nginx does. Confirm
  `myproject/staticfiles/bootstrap-5.3.3-dist/css/bootstrap.min.css` exists
  after `collectstatic` and that the paths match `deploy/nginx.conf`.
- `collectstatic` output is in `myproject/staticfiles/`; uploads go to
  `myproject/media/`.

## 7. Post-deploy checklist

```bash
# On the server
cd ~/IT-Project-REPO/myproject
source ../.venv/bin/activate
python manage.py check --deploy
python manage.py test myapp
```

- Visit `/login/`, `/register/`, `/home/`, `/professionals/`, `/view-bookings/`.
- Log in as a counsellor, create a slot; log in as a user, book it; cancel/reschedule.
- Verify static CSS/Bootstrap loads and a profile picture upload displays.
- Remember to stop/terminate cloud resources when finished to avoid charges.

## Operational notes

- After pulling new code: `uv pip install -r Requirements.txt`, `python manage.py migrate`,
  `python manage.py collectstatic --noinput`, `sudo systemctl restart wellness-whisper`.
- `DEBUG=False` requires `DJANGO_ALLOWED_HOSTS` to be correct or requests return 400.
- If nginx shows 403 on static/media, check `/home/ubuntu/IT-Project-REPO` directory
  permissions and that `collectstatic` ran.
