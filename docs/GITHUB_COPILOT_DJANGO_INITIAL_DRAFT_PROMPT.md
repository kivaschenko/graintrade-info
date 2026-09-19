# Prompt: Initial Django Monolith Draft

Copy the prompt below into GitHub Copilot after creating an empty repository. Add `README.md` from `DJANGO_MONOLITH_REPOSITORY_README.md` to the repository first.

```text
You are initializing a new repository for GrainTrade, a Telegram-first agricultural offer marketplace. Read README.md first and follow it as the product and architecture contract.

Implement Milestone 0 only: Foundation. Do not implement offers, categories, Telegram webhooks, parsing, alerts, payments, maps, Vue, APIs, queues, Redis, Celery, RabbitMQ, or any product screens.

Goal: create a minimal, production-conscious Django foundation that runs locally with PostgreSQL/PostGIS and rootless Podman on Fedora.

Technical requirements:
- Use a currently supported Django LTS release with GeoDjango.
- Use Python 3.12 and uv. Create a standards-based pyproject.toml and commit uv.lock.
- Configure PostgreSQL/PostGIS through environment variables. Do not hard-code credentials, hosts, or production URLs.
- Create a custom user model in apps/accounts before the first migration. Configure AUTH_USER_MODEL.
- Create apps/core for shared primitives and a health endpoint at GET /health that returns HTTP 200 and a small JSON status response.
- Use a conventional project layout: config/ for settings/URLs/ASGI/WSGI and apps/ for Django apps.
- Split settings safely for local and production environments, or use one settings module with explicit environment-based configuration. Set secure production defaults without preventing local development.
- Add a .env.example containing placeholders only. Ensure .env, local database files, Python virtual environments, test artifacts, and secrets are ignored by Git.
- Add a non-root Containerfile or Dockerfile compatible with Podman. Pin the Python base image version. Do not use autoreload in the production container command.
- Add a compose.yaml intended only for local development. It must include PostgreSQL with PostGIS and the Django service. Use explicit volume names and Fedora SELinux-compatible bind-mount labels only where a bind mount is necessary.
- Do not use host.docker.internal. The app must reach PostgreSQL through the Compose service name locally and environment configuration in production.
- Add a concise deployment note for rootless Podman and systemd Quadlet. Do not create a full production deployment configuration yet.
- Add pytest and a focused test for /health. Add the smallest test configuration needed to run it.
- Add formatting/linting only if it is lightweight and runs locally without external services. Ruff is acceptable; do not add a large toolchain.

Required verification:
1. uv sync --locked
2. uv run python manage.py check
3. uv run python manage.py makemigrations --check --dry-run
4. uv run pytest
5. podman compose config

Working rules:
- Make the smallest coherent implementation. Do not add a dependency unless it directly satisfies a requirement above.
- Do not substitute SQLite for PostgreSQL/PostGIS in the application configuration or tests unless you clearly explain an unavoidable test-only reason.
- Keep code, names, comments, and documentation in English.
- Do not commit secrets, database dumps, generated static files, or local environment state.
- Before editing, inspect the repository. If it is not empty, preserve existing user changes and report conflicts instead of overwriting files.
- At the end, summarize created files, key architectural decisions, exact verification results, and any command that could not run.
```

## Expected First Commit

The initial commit should be small and contain only the Django skeleton, configuration, custom user model, health check/test, container development files, dependency lock, and setup documentation. A reviewer should be able to understand every file without needing product-domain context.