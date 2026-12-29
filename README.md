# EPL Predict AI

Backend foundation for the EPL prediction platform. Prediction models and frontend functionality have not been implemented yet.

## Requirements

- Python 3.11 or newer
- Git
- Docker Desktop with Compose (optional, for PostgreSQL)

## Windows setup (PowerShell)

From the project root:

```powershell
Copy-Item .env.example .env
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

Ensure `py --version` reports Python 3.11 or newer before creating the environment.

PowerShell may block virtual-environment activation. For the current terminal only, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

The backend uses SQLite when `DATABASE_URL` is unset, so PostgreSQL is optional for local development. To use the included local PostgreSQL service:

```powershell
docker compose up -d db
```

Uncomment the `DATABASE_URL` example in `.env` to connect. The credentials in `docker-compose.yml` are for local development only; replace them before using a shared or production environment.

Start Django from the project root:

```powershell
python backend\manage.py migrate
python backend\manage.py runserver
```

## Environment configuration

Copy `.env.example` to `.env`. Django reads that file from the project root.

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Django signing key. The example value is only a placeholder. Set a private value of at least 50 characters outside development; Django rejects missing, short, or placeholder values when debug mode is off. |
| `DJANGO_DEBUG` | Django debug mode; defaults to `True` for local development. Set to `False` outside development. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames accepted by Django. Defaults to `127.0.0.1,localhost`. Set explicitly when debug mode is off. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional comma-separated trusted origins, including scheme (for example `https://example.com`). |
| `DATABASE_URL` | Optional in development: omit for local SQLite. Required when debug mode is off and must point to PostgreSQL. |
| `FOOTBALL_DATA_TOKEN` | Optional server-side Football-Data.org API token. Never expose it to frontend code or commit it. |
| `FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED` | Optional boolean. Defaults to `DJANGO_DEBUG`, so it is enabled in local development and disabled when debug mode is off. |
| `FOOTBALL_DATA_PROVIDER_RATE_LIMIT` | DRF anonymous-request throttle for the provider endpoint; defaults to `5/hour` per client IP. Use a DRF rate format such as `10/hour`. |
| `REDIS_URL` | Reserved for the future background-task integration; Redis is not currently used by the backend. |

CORS is not enabled because this repository has no separate-origin frontend yet. Add and configure CORS only when that integration requires it.

## Available endpoints

- `GET /api/health/` — reports application status and database connectivity. Returns `503` if the database cannot be reached.
- `GET /api/provider/competition/` — local-development connectivity check for the English Premier League through Football-Data.org. Disabled with a safe `503` response when `FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED` is false. When enabled, it requires `FOOTBALL_DATA_TOKEN` and applies the configured DRF throttle; provider failures do not expose credentials or upstream response details.

The provider endpoint returns selected competition fields only. Provider data is external input, not a prediction.

## Tests and checks

From the project root, with the virtual environment activated:

```powershell
python backend\manage.py check
python backend\manage.py test apps.core apps.data_ingestion
```

These commands use the configured database. The test suite mocks provider HTTP requests and does not require an API token or a live provider connection.

## Before production exposure

- Configure HTTPS at the deployment ingress or reverse proxy. Django's `check --deploy` currently reports that HSTS and HTTPS redirection are not configured; enable them only after the actual TLS/proxy behavior is verified.
- The provider endpoint is disabled by default when debug mode is off. If explicitly enabled in a deployment, protect it at the network edge; the built-in throttle uses Django's configured cache and the default local-memory cache is not shared across worker processes.
- The Compose PostgreSQL and Redis ports bind to loopback for local development. Replace the sample PostgreSQL credentials before using the stack outside a developer machine.

## Architecture notes

- Django REST Framework serves JSON API responses.
- PostgreSQL is supported through `DATABASE_URL`; SQLite is the local-development fallback.
- Provider access remains isolated in `apps.data_ingestion.provider`.
- No prediction model or frontend functionality is included yet. Predictions must not be presented until implemented and evaluated with time-based backtesting.
