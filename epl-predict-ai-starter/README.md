# EPL Predict AI — Starter

Initial development scaffold for an EPL prediction platform.

## Requirements
- Python 3.11+
- Node.js 20+ (frontend setup comes in the next milestone)
- Docker Desktop with Compose
- Git

## 1. Configure environment
Copy `.env.example` to `.env` and set `FOOTBALL_DATA_TOKEN` after registering at https://www.football-data.org/client/register.

## 2. Start infrastructure
```powershell
docker compose up -d db redis
```

## 3. Create Python environment
From the project root:
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

If PowerShell blocks activation, run:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 4. Run Django
```powershell
cd backend
python manage.py migrate
python manage.py runserver
```
Open http://127.0.0.1:8000/api/health/

## 5. Test the provider connection
With `FOOTBALL_DATA_TOKEN` configured, open:
http://127.0.0.1:8000/api/provider/competition/

The token is read only on the server. Never put it in frontend JavaScript or commit `.env`.

## Architecture decisions
- Provider responses are external inputs, not prediction outputs.
- Store normalized data before using it in models.
- Do not train on future information (temporal leakage).
- Keep prediction probabilities calibrated and evaluate with log loss and Brier score.
- This starter does not yet claim to produce reliable match predictions; the model is built in a later milestone.
