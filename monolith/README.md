# GrainTrade Monolith (Django)

First-draft monolith replacement focused on offers + ingest + search + notifications + landing pages.

## Included now
- Offer creation from web API and Telegram ingest endpoint
- Filter + semantic search (embedded vector in DB)
- No PostGIS, no map services, only `latitude` and `longitude`
- Unique slug URLs for offers and landing pages
- Notification channels (Telegram/Webhook) + analytics report endpoint
- Modern template UI without Django forms

## Apps
- `offers` — core offer domain and search API
- `ingest` — Telegram webhook ingest
- `notifications` — outbound channel delivery and report dispatch
- `landing` — slug-based marketing pages
- `core` — health endpoint

## Run locally
```bash
cd /home/runner/work/graintrade-info/graintrade-info/monolith
python -m pip install -r requirements.txt
cp .env.example .env
python manage.py makemigrations
python manage.py migrate
python manage.py runserver
```

## Key endpoints
- `GET /health/`
- `GET|POST /api/offers/`
- `POST /api/ingest/telegram-offers/`
- `POST /api/notifications/analytics-report/`
- `GET /offers/new/`
- `GET /offers/search/`
- `GET /offers/<slug>/`
- `GET /landing/<slug>/`

## Azure production baseline
- Container image built from `monolith/Dockerfile`
- Use PostgreSQL connection in `DATABASE_URL` (no PostGIS extensions needed)
- Run `python manage.py migrate` before starting app workers
