# Gridora API

Django REST Framework API for **Gridora**, a warehouse management system with a 5×5 floor (A1 = transfer point, 24 storage locations), role-based access (Admin / Auditor / Technician), pallet load/unload, a shuttle status record and an audit dashboard with 7-day occupancy history.

The UI, the full project documentation (`README.md`, `DESIGN.md`, `AI_USAGE.md`) and the Playwright suite live in the UI repository: **https://github.com/AlfiyaSiddique/gridora-ui**

**Hosted API (base URL):** https://gridora-api-hdj1.onrender.com (readiness: [`/health/`](https://gridora-api-hdj1.onrender.com/health/)). Hosted UI: https://gridora-ui.vercel.app. Every `/api/` endpoint except login requires a token. Sign in through the UI, or `POST /api/auth/login/` and send `Authorization: Token <token>`. The free Render instance sleeps when idle, so the first request can take about a minute.

## Supported runtime

- **Python 3.12** (developed and tested on 3.12.8; 3.11–3.13 are supported by Django 5.2)
- SQLite for local use; PostgreSQL for the hosted deployment

## Local setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env                  # optional; edit the placeholder passwords
python manage.py migrate --noinput    # creates the schema and the 25 floor locations
python manage.py seed_demo            # demo accounts, shuttle, one week of history
python manage.py runserver 127.0.0.1:8000 --noreload
```

The readiness endpoint is `GET /health/` (no authentication, and it checks the database). `GET /` also answers.

### Demo data (`seed_demo`)

`seed_demo` is safe to run any number of times:

| What | Behaviour |
| --- | --- |
| Demo accounts | Creates **or updates** `EVAL_ADMIN_*`, `EVAL_AUDITOR_*` and `EVAL_TECHNICIAN_*` (usernames default to `demo_admin`, `demo_auditor`, `demo_technician`). It sets the role, re-activates the account and applies the current password. It never touches any other user. |
| Shuttle | Creates `SHT-01` once. |
| Stock history | **Only when the pallet table is empty:** replays a deterministic 8-day sequence of loads and unloads (fixed random seed), ending roughly two-thirds full. It goes through the same service functions as the API, with back-dated timestamps relative to the seed time. If any pallet exists, stock is left untouched. |

If a password variable is missing, that account is created with an unusable password and a warning is printed.

**Destructive reset (separate, explicit):** `python manage.py reset_warehouse --sqlite-path <path>` deletes all pallet history and re-seeds. It refuses to run unless the configured database is SQLite **and** `--sqlite-path` resolves to that same file. User accounts are kept.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `SQLITE_PATH` | `./db.sqlite3` | SQLite database file. **Takes precedence over `DATABASE_URL`.** |
| `DATABASE_URL` | – | Hosted PostgreSQL URL (used only when `SQLITE_PATH` is unset) |
| `DJANGO_SECRET_KEY` | random per process | Set it in production. The API signs nothing it relies on (tokens are random DB rows). |
| `DJANGO_DEBUG` | `false` | Debug mode |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated host names |
| `CORS_ALLOWED_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | UI origins. The `localhost` ↔ `127.0.0.1` twin of each loopback origin is added automatically. |
| `WAREHOUSE_TIME_ZONE` | `Asia/Kolkata` | Calendar used to define "a day" for the history chart |
| `AUTH_TOKEN_TTL_HOURS` | `12` | API token lifetime |
| `LOGIN_THROTTLE_RATE` | `30/min` | Login attempts per client IP |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_{USERNAME,PASSWORD}` | – | Demo accounts created by `seed_demo` |

`.env.example` lists them with placeholders. A local `.env` file is loaded if present; real environment variables always win.

## Evaluator configuration

[`evaluation.json`](evaluation.json) sets `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS={ui_url}` and `WAREHOUSE_TIME_ZONE`, runs `python manage.py seed_demo` as setup, and uses `/health/` as the readiness path. It contains no secrets.

## Tests

```bash
python manage.py test
```

33 tests cover:
- stock rules (occupied, A1, duplicates, re-loading after unload, double unload)
- the database constraint that backs concurrent loads
- the full role × endpoint permission matrix
- user administration rules and session revocation
- history derivation (including "today equals the live count")
- seed idempotency
- the password hasher's parameters

## API overview

All endpoints are under `/api/` and need `Authorization: Token <token>` unless noted. Every error has the shape `{"detail", "code", "errors"?}`.

| Method & path | Roles | Purpose |
| --- | --- | --- |
| `POST /api/auth/login/` | public (throttled) | `{username, password}` → `{token, user}` |
| `POST /api/auth/logout/` | any | Revoke the token |
| `GET /api/auth/me/` | any | Current user |
| `GET /api/warehouse/` | any | All 25 locations with their in-stock pallet, plus summary counts |
| `POST /api/pallets/` | admin, technician | **Load:** `{pallet_number, barcode, product_name, quantity, location}` |
| `GET /api/pallets/{id}/` | any | Pallet record (including unloaded ones) |
| `POST /api/pallets/{id}/unload/` | admin, technician | **Unload** (409 if already unloaded) |
| `GET /api/dashboard/` | admin, auditor | Counts, units, oldest pallet, 7-day history and its definition |
| `GET /api/movements/?limit=25` | admin, auditor | Recent loads/unloads (audit ledger) |
| `GET /api/shuttle/` | any | Shuttle identifier, status, battery |
| `GET/POST /api/users/`, `PATCH /api/users/{id}/`, `POST /api/users/{id}/set-password/` | admin | List/create users, change role / name / access, reset password |

## Local vs hosted differences

| | Local / evaluation | Hosted (Render + Neon) |
| --- | --- | --- |
| Database | SQLite file (`SQLITE_PATH`) | Neon PostgreSQL (`DATABASE_URL`); the server's own disk is never used for data |
| Server | `runserver` | `gunicorn` (2 workers) |
| Concurrency | SQLite serialises writes; partial unique indexes enforce the stock rules | Same constraints, enforced by PostgreSQL |
| Startup | Manual `migrate` / `seed_demo` | The start command runs `migrate` and `seed_demo` (both idempotent) before gunicorn |
| Availability | Always on | Free tier sleeps after ~15 min idle; the first request can take ~1 minute |

The deployment is described in [`render.yaml`](render.yaml). Secrets (`DATABASE_URL`, `EVAL_*_PASSWORD`, `CORS_ALLOWED_ORIGINS`) are set in the Render dashboard, never in the repository.
