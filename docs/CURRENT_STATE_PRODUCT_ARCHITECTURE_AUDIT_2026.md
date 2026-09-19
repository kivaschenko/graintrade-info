# GrainTrade: Product and Architecture Recommendation (September 2026)

## Verdict

GrainTrade has a credible technical base, but it is currently optimized as a web marketplace rather than for the fastest real-world trading workflow: a farmer or trader creates, discovers, and responds to offers from a phone. The strategic direction should be **messenger-first offer capture, web-assisted decision making, and a small operational core**.

Do not replace everything. Retain PostgreSQL, PostGIS, the FastAPI backend, and the Vue web application. Shift the primary interaction from long forms and a separate in-app chat toward Telegram-led creation, alerts, and reply-to-offer conversations. Treat the web app as the place to inspect, verify, search, administer, and pay.

This plan assumes the site is paused and has no active users. That makes this the right time to remove unused product surfaces instead of carrying compatibility code.

## Current-State Assessment

### What is still current

- **Structured categories are necessary.** Commodity, variety/grade, delivery term, currency, quantity, quality attributes, and status are business data, not old UX. They enable reliable matching, reporting, alerts, and payments.
- **PostGIS radius search is correct.** Physical distance, ports, regions, and delivery terms are deterministic constraints. PostGIS is cheaper, more accurate, and easier to operate than using vector similarity for this task.
- **Maps have a supporting role.** A map is useful for logistics-oriented users, regional supply visibility, and route context. It should be an optional exploration and verification view, not a required step in posting or a primary navigation model on mobile.
- **Filters remain valuable for serious buyers.** Replace the large filter form as the first experience with a query bar and suggested chips, but retain precise filters as an expandable control for procurement users.
- **Your foundations are unusually well aligned with this direction.** The project already has bilingual LLM/regex offer parsing, Telegram message IDs linked to items, Telegram notifications, automatic address geocoding in the current offer form, PostGIS, and an event path from offers/messages to notifications.

### What is dated or overbuilt for a solo founder

- The form-led offer flow exposes database fields before it proves value. It asks a mobile user to do work that text parsing and a short confirmation can do.
- The full-screen map/cluster experience is expensive in frontend complexity and Mapbox usage, while it is not the fastest way to find a specific trade.
- A separate WebSocket chat service duplicates a capability users already have in Telegram and WhatsApp, while adding authentication, delivery, moderation, notification, and support burden.
- Six deployable services plus RabbitMQ, Redis, PostgreSQL/PostGIS, Airflow/Delta-style pipeline, and a landing service is too much operational surface for the current validation stage.
- Current search lacks PostgreSQL full-text search. This matters before any dedicated search or vector system.

## Product Direction: Conversation to Confirmed Offer

The target experience should be:

1. User sends Telegram: `Sell 500 t milling wheat, 12.5%, DAP Odesa, $218/t, October.`
2. Bot extracts fields, normalizes commodity, delivery terms, dates, and location; it geocodes the address or asks one concise clarification.
3. Bot replies with a compact preview and buttons: `Publish`, `Edit price`, `Edit location`, `Cancel`.
4. On publish, the structured offer is saved in PostgreSQL and indexed for deterministic search.
5. Interested users receive a matched alert and can reply from the Telegram offer context. The website opens only when richer comparison, map context, profile verification, payment, or account controls are needed.

Use the same parse-and-confirm flow in the mobile web app. Voice notes can be transcribed and passed through the same parser later; do not make voice the first dependency.

### Channel choices

| Channel | Recommendation | Reason |
|---|---|---|
| Telegram | Make it the first external channel | Existing capability, bot-friendly, strong fit for the initial Ukraine/CEE audience. |
| WhatsApp | Add only after Telegram proves activation | It may be important internationally, but template approval, business verification, conversation pricing, and support are operational work. Use an approved BSP; never automate personal accounts. |
| In-app chat | Remove now | With no active users, keeping a separate chat service creates cost and maintenance without product value. Preserve no compatibility layer unless you identify legal data-retention obligations. |
| Slack | Do not use for farmer/trader communication | It is suitable for internal operations or enterprise account teams, not a broad agricultural marketplace. |
| Email | Keep for receipts, account recovery, and high-value digests | It is a durable secondary channel, not the real-time negotiation surface. |

Do not promise a "unified inbox" across personal WhatsApp/Telegram accounts. Start with messages exchanged through GrainTrade business/bot identities and explicit user consent. Cross-channel identity mapping, retention policy, opt-outs, and message history are a compliance and support product, not merely an API integration.

## Search and Data: Correct Tool for Each Question

Keep one PostgreSQL database as the system of record. Add capabilities in this order:

1. **PostgreSQL full-text search** over title, description, aliases, and location labels, with Ukrainian and English normalization where practical.
2. **PostGIS** for exact radius, region, port, and route-adjacent logic. Store the entered location text, normalized administrative location, coordinates, and geocoding confidence separately.
3. **Rule-based matching** for hard requirements: crop, grade, amount, price/currency, Incoterms, availability date, and radius.
4. **Optional pgvector in the same PostgreSQL instance** for semantic recall of unstructured descriptions, synonyms, and vague queries such as "feed wheat near Mykolaiv." Use it to generate candidates, then apply SQL/PostGIS filters and rank transparently.

A standalone vector database should not replace address or category search. Embeddings are approximate and non-auditable for constraints such as `FOB`, `within 80 km`, `$220/t`, or `500 t`. They also add sync, monitoring, backups, cost, and a second source of truth. The sensible early architecture is PostgreSQL + PostGIS + FTS; add `pgvector` only when search logs show that semantic queries materially improve successful matches.

Categories should become a versioned taxonomy with aliases, translations, and a catch-all `other` plus human review queue. Do not hard-code category options in frontend components. The backend should own the canonical taxonomy and the parser should return both its selected category and confidence.

## UX Recommendation

- Make a single conversational query field the first control: `I need 200 t corn delivered to Cherkasy under 8,600 UAH.` Show parsed chips and results immediately.
- Keep advanced filters behind `Refine`; persist saved searches and alerts rather than making users repeat forms.
- Design offer cards for scanning: commodity and direction, quantity, price/unit/currency, delivery, location/distance, freshness, seller trust signals, and a single `Contact` action.
- Make maps an item-detail and optional results mode. Default mobile results to a list, with `Map` as a switch. Cluster only at high result density and provide list/map synchronization.
- Replace multi-column desktop-first form behavior with a one-screen mobile composer and an editable structured confirmation. The current address-first geocoding work is a useful step in this direction.
- Measure activation, not clicks: time to first published offer, parse-to-publish rate, matched-alert open/reply rate, reply-to-deal rate, retention, and cost per activated user.

## Architecture for a Solo Developer

Target a deployable core of **backend + PostgreSQL/PostGIS + frontend/static site**. Add one worker process only after a concrete scheduled or asynchronous job needs it. Keep Redis only when it demonstrably helps rate limiting, queues, or caching.

- Move parser, Telegram webhook handling, matching, and notifications into modules of the backend or one dedicated worker. Use a database outbox/job table first; retain RabbitMQ only when delivery volume or independent consumers justify it.
- Do not split a service until it has a distinct scaling, reliability, or ownership requirement. The current notification service reads backend tables directly, so it is already schema-coupled without gaining true service independence.
- Keep commodity analytics outside this repository. The separate commodity-analytics project may use Airflow, a star schema, or Snowflake for analytical workloads, but GrainTrade should consume only a small versioned API or published dataset when a user-facing feature needs it.
- Keep Vue for the operator/desktop experience. Deliver Telegram-first mobile value before committing to native mobile apps. A PWA is a later wrapper, not the product strategy.
- Add an outbox plus idempotency keys for inbound messenger events, publish actions, and payment webhooks. Bot providers retry requests; duplicate offers and messages will otherwise become a trust problem.

## Django Monolith Decision

### Recommendation: yes, rebuild the retained product as Django

For this paused product with no active users, a Django monolith is a sensible investment. It consolidates the things a solo marketplace developer otherwise has to assemble and maintain separately: authentication, permissions, admin back office, ORM, migrations, forms, validation, sessions, security defaults, and staff workflows. GeoDjango works with PostGIS, so deterministic radius and region search remain first-class database operations.

This is **not** primarily a hardware optimization. A small FastAPI app and a small Django app have similar idle resource use. The gain comes from deleting the chat, notification, queue, and duplicated data-access services, and from using Django's mature built-ins instead of custom application infrastructure. The price is learning Django's conventions and accepting its ORM/admin patterns. That trade is favorable here.

Do not translate the old system file by file. Start a clean Django project and recreate only the validated target flow. Porting old routers, models, Vue assumptions, payment integrations, and deployment configuration would carry the same complexity into a new framework.

### Target shape

```text
graintrade/
	config/                 Django settings, URLs, ASGI/WSGI
	apps/
		accounts/             custom user model, profiles, staff roles
		offers/               taxonomy, offer drafts, published offers, GeoDjango search
		telegram/             webhook, parse-confirm-publish conversation
		alerts/               saved searches, delivery records, management command worker
		core/                 shared settings, health check, audit/outbox primitives
	templates/              Django admin and minimal server-rendered pages if useful
	static/                 small public assets
	tests/                  behavior-focused tests by app
```

Keep Vue only if it demonstrably gives a better interactive offer search/map experience. For the first pilot, Django templates plus a small amount of progressive enhancement are enough for the public offer detail, search list, and admin pages. A Telegram-first flow does not need an SPA. If Vue survives, make it a separate, thin frontend that consumes a deliberately small Django API; do not rebuild Vue and Django at the same time.

Use Django admin as the initial operations console: review taxonomy aliases, inspect parse failures, correct draft offers, pause abusive listings, and view alert deliveries. It is not the customer product, but it removes weeks of internal-tool work.

### Explicit technical choices

| Concern | Choice | Reason |
|---|---|---|
| Framework | Django with GeoDjango and a currently supported LTS release | Integrated admin, auth, migrations, and PostGIS support. |
| API | Start with ordinary Django views; add Django REST Framework only for a real Vue/mobile API boundary | Avoid building two interfaces before validating the workflow. |
| Async work | Django management command started by systemd/Quadlet, backed by a PostgreSQL jobs/outbox table | No Celery, Redis, or RabbitMQ until throughput/retry requirements prove they are needed. |
| Telegram | One webhook view plus an idempotent update table | Durable and simple; bot retries cannot create duplicate offers. |
| Database | Existing PostgreSQL/PostGIS, with a new Django-owned schema/migration history | Keep one operational database; do not bind the new domain to legacy tables. |
| Frontend | Telegram first; server-rendered mobile web second | Eliminates immediate SPA and API maintenance work. |
| Packages | `uv` with `pyproject.toml` and committed `uv.lock` | Fast, repeatable installation without Poetry. |
| Containers | Rootless Podman + Quadlet | Fits Fedora and keeps runtime supervision explicit. |

Avoid Django Channels, Celery, Elasticsearch, a vector database, and a microservice split in the first release. None is required for text parsing, webhook handling, PostGIS search, an admin console, or a scheduled alert loop.

### Migration roadmap

#### Stage A: Decide scope and preserve evidence (1-2 days)

1. Archive the existing repository state with a tag and database backup. Do not make the old app the migration target.
2. Write a one-page target contract manually: users, category aliases, offer draft, published offer, saved search, Telegram update, outbound delivery, and audit/outbox event.
3. Declare legacy components `delete`: chat-room, standalone notifications, RabbitMQ, Redis unless a measured need survives, in-repository data-pipeline, Mapbox-first pages, and payment/subscription features until the pilot has usage.
4. Choose whether this Django project replaces the repository root or lives in a new repository. Prefer a new repository if a clean Git history will help you think clearly; preserve this repository read-only as a portfolio archive.

**Exit condition:** you can describe the first user flow in one sentence and name every persisted model it needs.

#### Stage B: Build the thin vertical slice (5-8 days)

1. Bootstrap Django with uv, a custom user model from day one, PostgreSQL/PostGIS settings, environment-based configuration, and health check.
2. Create `offers` models and migrations for taxonomy, location, draft, published offer, and status transitions. Use GeoDjango `PointField` and database constraints for invariants.
3. Configure Django admin for all models, with filters for status, commodity, region, and parse confidence. Build no custom staff dashboard.
4. Add exact full-text/radius search and tests for both. Keep mapping optional and absent from the initial request path.
5. Create a simple public, mobile-first offer list/detail page with safe filtering. Use server-rendered pages first.

**Exit condition:** a staff user can create, publish, pause, search, and inspect an offer through Django admin and the public web page.

#### Stage C: Add Telegram without automation risk (5-8 days)

1. Add a webhook endpoint protected by Telegram's secret token; persist each update ID before processing it.
2. Implement a deterministic parser for a small Ukrainian/English format. Use the existing LLM parser only behind a boundary that returns a draft and confidence, never a published offer.
3. Render a concise draft preview and support `Publish`, `Cancel`, and edit-one-field actions. Record the original text and every correction.
4. Use Django transactions and an outbox record when publishing. Send Telegram responses after commit so retries cannot create mismatched state.
5. Write end-to-end tests with captured Telegram update fixtures for duplicate, malformed, and ambiguous messages.

**Exit condition:** an allow-listed pilot user can publish one offer from Telegram, see it on the web, and safely retry the same update.

#### Stage D: Add alerts and controlled operations (3-5 days)

1. Implement saved searches with explicit commodity, direction, location/radius, and price conditions.
2. Run a single idempotent management command on a systemd/Quadlet timer to process the jobs/outbox table and send Telegram alerts.
3. Add delivery status, retry limit, and failure visibility in Django admin. Do not add a queue broker merely for scheduled alerts.
4. Add database backup verification, structured logs, and a minimal metric page before accepting external users.

**Exit condition:** one alert can be delivered once, recorded, retried safely after a transient failure, and audited by the operator.

#### Stage E: Retire legacy code deliberately (2-4 days)

1. Confirm the Django slice meets its acceptance tests, then remove old Compose services and stale deployment/docs from the active repository.
2. Do not migrate old data unless it is necessary for pilot value. If needed, write one import command from a documented export; do not share legacy tables between apps.
3. Retire the FastAPI deployment only after an end-to-end Podman/Quadlet staging run and a database restore test.
4. Keep the legacy code tagged or archived, not half-running beside the monolith.

**Exit condition:** production has one Django web service, PostgreSQL/PostGIS, static assets, and only a timer/worker when alerts are enabled.

### Stop conditions

- Stop the framework migration if Stage B exceeds two weeks without a working offer lifecycle. Reduce scope; do not add APIs, maps, payments, or semantic search to compensate.
- Do not implement billing or WhatsApp until a small Telegram pilot demonstrates repeat publishing and meaningful replies.
- Do not migrate historical records just because they exist. Migrate only data required for a real user or compliance obligation.

## KISS Refactor Roadmap

### Principles and boundaries

- **Write the core yourself.** Use Copilot for narrow questions, tests, repetitive wiring, and review; keep feature design, data contracts, migrations, and deletion decisions manual. Read every generated diff before applying it.
- **One deployable application first.** Keep the FastAPI backend as the single owner of HTTP API, Telegram webhook, parsing orchestration, offer matching, and outbound messages.
- **One source of truth.** PostgreSQL/PostGIS owns users, offers, taxonomy, alert subscriptions, delivery records, and background jobs. Do not introduce a vector store, RabbitMQ, Redis, or a second operational database until a measured need exists.
- **One visible user flow.** Receive Telegram text -> parse -> user confirms -> publish -> match -> user contacts seller. Everything else is secondary until this works.
- **Delete by evidence.** Before each deletion, search imports/references, remove the deployment entry point, run the narrow test/build, then delete stale documentation in the same pull request.

### Tooling decision: `uv` and Podman

Replace Poetry with **uv**, but do it once for the surviving backend rather than converting every legacy service. The current backend uses Poetry only for dependency resolution and image installation, so uv reduces dependency-install time and avoids installing Poetry inside the production image. Commit `pyproject.toml` and the generated `uv.lock`; use `uv sync --locked` locally and `uv export --locked` or `uv sync --frozen` in CI/container builds. Keep the project on Python 3.12 until the refactor is stable. Do not mix Poetry and uv lockfiles in the same maintained service.

Podman is a sound Fedora 44 choice. OCI images and Dockerfiles are generally compatible, so the application does not need a Docker-specific rewrite. The production change is operational: use rootless Podman, build with `podman build`, run local Compose-compatible development with `podman compose`, and use systemd Quadlet units for durable production services. Treat Compose as development convenience, not the production process supervisor.

Before switching production, make these small changes to the surviving services:

1. Remove development-only `--reload` from container commands; run one explicit production server command and a non-root container user.
2. Remove `host.docker.internal` dependencies. A rootless Podman container cannot reliably reach host services that way; use the Hetzner PostgreSQL hostname/private network, or `host.containers.internal` only for local development where it is verified.
3. For bind mounts on Fedora, use SELinux labels such as `:Z` for private mounts or `:z` for shared mounts. Prefer named volumes or remote PostgreSQL in production so the app has few writable mounts.
4. Pin base images by a tested version or digest and use fully qualified image references, for example `docker.io/library/python:3.12-slim`.
5. Validate rootless port publishing, filesystem ownership, health checks, environment-file permissions, database TLS, and restart-after-reboot before retiring Docker.

The migration should finish with one canonical command set: `uv sync --locked`, `uv run pytest`, `podman build`, `podman compose up` for development, and `systemctl --user` or system-level Quadlet units for production. Avoid keeping parallel Docker and Podman deployment documents once Podman is accepted.

### Phase 0: Freeze and baseline (1-2 days)

1. Create a `refactor/telegram-first` branch and make a database backup. Keep the backup outside the repository and record restoration steps privately.
2. Inventory every running service, environment variable, domain/DNS record, scheduled job, and external account. Mark each as `keep`, `replace`, or `delete` in a short private checklist.
3. Rotate every credential ever committed or placed in tracked configuration. Remove active values from repository history/configuration where feasible; use local `.env` files excluded by Git and production secrets outside Git.
4. Choose a supported PostgreSQL version with PostGIS and pin Python, Node, and container image versions. Fedora 44 is a good development and host OS choice, but container images should be distribution-agnostic and version-pinned so production behavior does not depend on the host.
5. Migrate the retained backend from Poetry to uv in one focused change: generate and commit `uv.lock`, update the Dockerfile, and validate a clean locked install plus tests before touching application code.
6. Make the current backend test suite and frontend build pass before restructuring. Record the command and baseline failures; do not fold unrelated repairs into the refactor.
7. Prove the minimal stack under rootless Podman on Fedora: image build, local frontend/backend connection, database connection, health check, and restart.

**Exit condition:** a restorable database backup exists, secrets are rotated, and the current build/test baseline is known.

### Phase 1: Delete inactive services (3-5 days)

1. Remove `chat-room` from both Compose files, frontend environment configuration, Apache/proxy configuration, documentation, and CI/CD. Remove its source directory, tests, migration files, and dependencies only after no references remain.
2. Remove chat UI routes, components, buttons, WebSocket clients, notification handlers, queues, and database tables/migrations that exist solely for chat. Do not delete shared `users` or `items` schema accidentally.
3. Remove RabbitMQ if its only remaining consumers/producers are notifications or chat. Replace the minimum required reliable work with a PostgreSQL `jobs` or `outbox_events` table processed by one explicit command such as `python -m app.worker`.
4. Merge only the needed notification behavior into the backend: Telegram publishing, alert delivery, password recovery, and receipts. Keep outbound delivery records with provider message ID, status, retry count, and timestamps.
5. Make the landing service static or remove it if the Vue frontend/hosting platform can serve the necessary public pages.

**Exit condition:** local deployment starts only the backend, frontend, and PostgreSQL/PostGIS. No frontend code calls port 8001 or opens a WebSocket.

### Phase 2: Establish a small offer domain (4-7 days)

1. Define a compact offer schema manually: direction, commodity/category, quantity/unit, price/currency/unit, delivery term, free-text location, normalized location, coordinates, availability date, quality notes, author, status, and timestamps.
2. Move category definitions to backend-managed reference data with stable identifiers, Ukrainian/English names, aliases, and an `other` path. Keep the taxonomy intentionally small at launch.
3. Add explicit lifecycle states: `draft`, `published`, `paused`, `expired`, and `archived`. Publish is a deliberate command, never an automatic side effect of parsing.
4. Add PostgreSQL full-text search and appropriate B-tree/GiST indexes. Retain PostGIS for distance and region logic. Do not add a vector database or `pgvector` in this phase.
5. Write focused tests first for offer validation, parser-to-draft mapping, publish authorization, full-text search, and radius search. These are the durable business rules worth owning manually.

**Exit condition:** a user can create and find a structured offer through backend API tests without the legacy form, map, or message service.

### Phase 3: Build Telegram capture (5-10 days)

1. Implement one Telegram webhook endpoint with signature/secret validation, idempotency keyed by Telegram update ID, structured logging, and an allow-list or invite-only pilot mode.
2. Support only three intents: create offer, search offers, and help. Use rules and reference data first; send ambiguous text to the existing LLM parser only as an assistive fallback.
3. Return a draft preview with `Publish`, `Cancel`, and one-field edit actions. Store original text, parser version, confidence, and user corrections for later improvement.
4. Implement saved searches and one simple alert type only: a newly published offer matches explicit commodity, direction, location/radius, and price conditions.
5. Link users to a minimal responsive web detail page for trust profile, richer results, and map context. Do not require the web app to complete the basic bot flow.

**Exit condition:** five pilot users can publish and search offers entirely through Telegram, with no duplicate updates and no automatic publication from an uncertain parse.

### Phase 4: Rebuild web UX around the proven flow (3-7 days)

1. Replace the primary multi-field offer form with a message composer and editable parse confirmation. Retain advanced fields only after the first confirmation.
2. Make results a mobile-first list. Put exact filters in `Refine`; make map mode optional and load it only on demand.
3. Keep one `Contact` action. In the pilot, this can open the GrainTrade Telegram bot context or reveal a consented contact route; do not rebuild synchronous in-app chat.
4. Remove dead Mapbox clustering, form, analytics, payment, and subscription code only when it is outside the pilot's business model. Keep the user-facing navigation short.

**Exit condition:** the mobile web experience supports the same core flow as Telegram and adds only clear decision support.

### Phase 5: Operate cheaply and decide (ongoing, 30 days of pilot)

1. Deploy on Fedora 44 with rootless containers using Podman Compose or Docker Compose, systemd-managed services, firewall rules, automatic security updates, and encrypted off-host database backups. Fedora's rapid release cadence requires a planned upgrade at least annually; do not treat a single Fedora release as a forever server image.
2. Keep production minimal: PostgreSQL/PostGIS and backend on the Hetzner host; serve frontend static assets through Caddy, Nginx, or a CDN. Start the worker only if alerts/jobs are active.
3. Track four metrics manually or in a small dashboard: inbound messages, confirmed publishes, qualified matches, and reply/contact rate. Add cost and weekly active pilots beside them.
4. Conduct 10 structured interviews. Continue only when users repeatedly publish, respond, or pay; otherwise narrow the target segment or the offer type before adding channels/features.

**Exit condition:** evidence, rather than architecture preference, determines whether to add WhatsApp, paid alerts, `pgvector`, or an analytics integration.

## 90-Day Execution Plan

### Days 0-14: Baseline, secure, and remove chat

- Rotate credentials that appear in repository configuration/history, remove them from tracked files, and use environment/secret management. Treat exposed credentials as compromised.
- Add product analytics events for registration, inbound bot message, parse result, offer preview, publish, alert delivery, contact, and reply.
- Add parser fixtures for Ukrainian and English offers, malformed offers, ambiguous locations, and unsafe/invalid values. Do not allow an LLM to publish automatically.
- Add PostgreSQL FTS and query logging before adding vectors.
- Delete the chat-room service and all of its deployment, frontend, queue, database, and documentation references.
- Define the smallest offer schema and taxonomy contract before changing the UI.

### Days 15-45: Validate messenger-first capture

- Ship Telegram `/start`, account linking, text offer/search parsing, preview/confirm/edit/cancel buttons, and opt-in matching alerts.
- Route each bot action through a durable idempotent job/outbox flow. Store raw input, structured parse version, confidence, corrections, and user approval for continuous improvement.
- Simplify the website: conversational search plus results; mobile offer composer; advanced filters and map as secondary views.
- Interview 10-15 active target users. Validate whether they post, receive matches, and reply without opening the website.

### Days 46-90: Decide with evidence

- If Telegram users publish and respond, add paid alerts, saved searches, seller verification, and reply attribution before WhatsApp.
- Add WhatsApp only for a validated segment and one narrow flow, such as alerts or inbound offer capture. Budget for compliance and conversation costs.
- Run a small paid pilot around verified matching or high-value alerting. Do not monetize charts, AI labels, or map access before they predict deal completion.

## Decision Rules

- Build a feature only when it reduces time to a verified trade, increases qualified matches, or supports paid retention.
- Use AI to extract, normalize, explain, and suggest; use deterministic database rules to filter, enforce, and transact.
- Prefer one database and one deployable workflow over a microservice unless load, failure isolation, or team boundaries prove otherwise.
- Keep the map, taxonomy, and filters as tools for precision. Remove them from the path that blocks a user from saying what they want in plain language.

## Evidence Reviewed

- [docker-compose.yaml](../docker-compose.yaml): six always-on application services and health checks.
- [frontend/src/router/index.js](../frontend/src/router/index.js): form, filters, map, analytics, and subscription-led web routes.
- [frontend/src/components/ItemForm.vue](../frontend/src/components/ItemForm.vue): structured form with address input and automatic geocoding direction.
- [notifications/app/model.py](../notifications/app/model.py): notification service queries core business tables directly.
- [parsers/parsers/db_loader.py](../parsers/parsers/db_loader.py) and [parsers/README.md](../parsers/README.md): existing text extraction and Telegram-import foundation.
- [docs/BUSINESS_AUDIT_2026_MODERNIZATION.md](BUSINESS_AUDIT_2026_MODERNIZATION.md): existing modernization direction toward natural language and unified messaging.
