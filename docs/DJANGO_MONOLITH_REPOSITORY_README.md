# GrainTrade

Telegram-first agricultural offer marketplace for Ukraine/CEE traders and farmers.

## Product Goal

Make a structured offer from a short Telegram message, let the author confirm it, then match it against saved searches. The website supports trust, inspection, search, and operations; it is not the primary data-entry path.

Example:

```text
Sell 500 t milling wheat, 12.5%, DAP Odesa, $218/t, October.
```

The bot returns a draft. It never publishes an AI-parsed offer without explicit user confirmation.

## Scope

The first release supports only:

1. Telegram account linking and inbound webhook updates.
2. Offer draft, review, edit, publish, pause, and expiry lifecycle.
3. A small bilingual commodity taxonomy with aliases.
4. PostgreSQL full-text and PostGIS radius/region search.
5. Saved searches and Telegram alerts.
6. Django admin for taxonomy, offers, parse failures, alert delivery, and moderation.
7. Mobile-first public offer list and detail pages.

Not in the first release:

- In-app chat, WebSockets, Django Channels, Slack, WhatsApp, or a unified inbox.
- RabbitMQ, Redis, Celery, Airflow, Elasticsearch, standalone vector databases, or microservices.
- Payments, subscriptions, analytics dashboards, native apps, or a Mapbox-first UI.
- Automatic AI publishing, voice input, and historical data migration unless required by a pilot user.

## Architecture

```text
Telegram Bot -> Django webhook -> PostgreSQL/PostGIS
                              -> draft confirmation -> published offer
                              -> jobs/outbox -> Telegram alert

Mobile web -> Django views -> PostgreSQL/PostGIS
Django admin -> operations and moderation
```

Use one Django project and one PostgreSQL/PostGIS database as the operational source of truth. Run a Django management command from a systemd/Podman Quadlet timer only when outbound alerts or jobs are enabled.

Suggested layout:

```text
config/                 settings, URLs, ASGI/WSGI
apps/
  accounts/             custom user model, profiles, staff roles
  offers/               taxonomy, drafts, offers, GeoDjango search
  telegram/             webhook and parse-confirm-publish flow
  alerts/               saved searches, deliveries, jobs/outbox
  core/                 health check, shared primitives
templates/              server-rendered public pages
static/                 small public assets
tests/                  behavior tests grouped by app
```

## Technology Choices

| Concern | Choice |
|---|---|
| Application | Django with GeoDjango and a supported LTS release |
| Database | PostgreSQL with PostGIS |
| Search | PostgreSQL full-text search plus deterministic SQL/PostGIS filters |
| API | Django views first; add DRF only for a proven external API boundary |
| Background work | PostgreSQL jobs/outbox plus Django management command |
| Package manager | `uv`, `pyproject.toml`, committed `uv.lock` |
| Containers | Rootless Podman; Quadlet/systemd for production |
| Frontend | Telegram first, server-rendered mobile web second |

Use an LLM only to produce a candidate draft for ambiguous text. Deterministic validation owns business constraints such as quantity, price, currency, delivery terms, location, and offer status.

## Data Rules

- Use a custom Django user model from the first migration.
- Persist raw Telegram update ID before processing it. Processing must be idempotent.
- Persist original input text, parser version, confidence, normalized fields, corrections, and user approval.
- Store entered location text, normalized location, coordinate point, and geocoding confidence separately.
- Use explicit offer states: `draft`, `published`, `paused`, `expired`, `archived`.
- Publish inside a database transaction and create an outbox event in the same transaction.
- Use category IDs owned by the backend. Categories have Ukrainian/English labels, aliases, and an `other` review path.

## Development Workflow

```bash
uv sync --locked
uv run python manage.py migrate
uv run python manage.py runserver
uv run pytest
podman compose up --build
```

Production requirements:

- Run containers as a non-root user.
- Use environment files/secrets outside Git.
- Pin image versions or digests.
- Use database TLS and encrypted off-host backups.
- Prefer no bind mounts in production. On Fedora, label required mounts with `:Z` or `:z`.
- Do not depend on `host.docker.internal`; use an explicit database hostname/network.
- Remove autoreload from production commands.

## Delivery Plan

### Milestone 0: Foundation

- Create project with uv, Django, GeoDjango, PostgreSQL/PostGIS, custom user model, environment configuration, health check, tests, and Podman build.
- Configure Django admin and verify database migration/restore.

**Done when:** a clean environment can build, migrate, run tests, and start under rootless Podman.

### Milestone 1: Offer Lifecycle

- Build taxonomy, location, offer draft, published offer, status transitions, full-text search, and radius search.
- Add Django admin and minimal public list/detail pages.

**Done when:** an operator can publish, pause, search, and inspect an offer without legacy services.

### Milestone 2: Telegram Draft Flow

- Add verified webhook, idempotent update storage, deterministic parser, optional LLM fallback, preview, publish/cancel/edit actions, and end-to-end tests.

**Done when:** an allow-listed user publishes an offer through Telegram, retries the update safely, and sees the offer on the web.

### Milestone 3: Matching and Alerts

- Add saved searches, jobs/outbox processing, Telegram deliveries, retries, and admin visibility.

**Done when:** one matching alert is delivered exactly once or retried safely and is visible in Django admin.

### Milestone 4: Pilot

- Invite five users, measure confirmed publishes, qualified matches, and reply/contact rate.
- Conduct interviews before adding payments, WhatsApp, maps, semantic search, or more infrastructure.

## Copilot Working Agreement

- Prefer the smallest correct change. Do not refactor unrelated code.
- Read nearby code and tests before editing. Explain the local hypothesis and run the narrowest relevant test after each change.
- Do not add a service, queue, cache, API framework, package, or JavaScript framework without a concrete accepted requirement.
- Keep business logic in Django models/services and deterministic validators; do not trust LLM output as authority.
- Write migrations deliberately and review generated migrations before applying them.
- Add tests for state transitions, webhook idempotency, authorization, search constraints, and outbound delivery retries.
- Keep code and comments in English. Keep user-facing Ukrainian/English text in translations or structured configuration.
- Never commit secrets, production URLs with credentials, or database dumps.

## Decision Rules

Build a feature only when it reduces time to a verified trade, increases qualified matches, or supports paid retention. Keep maps, filters, and AI as supporting tools, never barriers between a user and a published or discovered offer.