# 🌾 GrainTrade - Agricultural Trading Platform

> Note for reviewers and potential employers
>
> This repository is now public as part of my portfolio. GrainTrade is my ongoing pet project: a production-deployed, microservices-based marketplace for agricultural commodities in Ukraine. You can explore the live site at https://graintrade.info/.
>
> Highlights:
> - End-to-end ownership: architecture, backend (FastAPI), frontend (Vue 3), infrastructure, CI/CD.
> - Event-driven microservices: RabbitMQ, Valkey caching, WebSocket real-time chat/notifications.
> - Observability and security: Prometheus + Grafana, Apache reverse proxy, SSL, rate limiting.
>
> What to expect:
> - Active development: some features are evolving; APIs and UI may change.
> - Clear structure: each service lives in its own folder with dedicated Dockerfiles and docs.
> - Quick tour: start with the sections “Architecture Overview”, “Features”, and “Quick Start”.
>
> Useful links:
> - Production: https://graintrade.info/
> - Architecture audit: [ARCHITECTURE_AUDIT.md](ARCHITECTURE_AUDIT.md)
> - Business roadmap: [docs/ProjectAudit_BusinessRoadmap.md](docs/ProjectAudit_BusinessRoadmap.md)
> - **Licensing**: Available under dual licensing (AGPL v3 open-source + commercial). See [License](#license) section.
>
> I’m happy to walk through design decisions, trade-offs, and next milestones. Feel free to reach out via email listed below.

[![License](https://img.shields.io/badge/license-AGPL%20v3%20%2B%20Commercial-blue.svg)](LICENSE)
[![Docker](https://img.shields.io/badge/Docker-Compose-blue)](docker-compose.yaml)

GrainTrade is a microservices platform for agricultural commodity trading in Ukraine.

- Production: https://graintrade.info/
- Architecture audit: [ARCHITECTURE_AUDIT.md](ARCHITECTURE_AUDIT.md)
- Business roadmap: [docs/ProjectAudit_BusinessRoadmap.md](docs/ProjectAudit_BusinessRoadmap.md)


## Services

| Service | Port | Role |
|---|---:|---|
| Backend | 8000 | Main API |
| Chat Room | 8001 | Real-time chat |
| Notifications | — | Email/notification workflows |
| Landing Service | 8003 | Marketing pages |
| Frontend | 8080 | Vue web app |

The stack uses Neon for PostgreSQL and includes private RabbitMQ and Valkey containers.

## Quick Start (Local via Docker)

### Prerequisites

- Docker and Docker Compose
- Git

### 1. Clone and configure

```bash
git clone https://github.com/kivaschenko/graintrade-info.git
cd graintrade-info
cp .env.example .env
```

Edit `.env` and set your Neon `DATABASE_URL`, unique `RABBITMQ_PASS`,
`JWT_SECRET`, and `RECOVERY_SECRET`. URL-encode special characters in the
Neon username and password. Set the payment, email, Telegram, CAPTCHA, and
Mapbox values for any integrations you use.

### 2. Build and start

```bash
docker compose up --build -d
```

### 3. Verify

```bash
docker compose ps
curl http://localhost:8000/health
curl http://localhost:8001/health
curl http://localhost:8003/health
```

Main URLs:

- Frontend: http://localhost:8080
- Backend docs: http://localhost:8000/docs
- Chat docs: http://localhost:8001/docs
- RabbitMQ management: http://localhost:15672

The example sets `ENV=production`, which hides the backend API docs. Set
`ENV=development` in `.env` to view them locally.

The subscription checker runs on its daily schedule. Notifications is a
background consumer, not an HTTP API. RabbitMQ's AMQP port and Valkey are
available only to containers on the private Compose network.

## Development with Docker Compose

Use the development Compose file to run the Vue frontend, FastAPI backend, and
chat service with source files mounted from the host. Backend and chat Python
changes reload automatically; the Vue dev server provides hot reload. The
services use `DATABASE_URL` from the root `.env` to connect to your Neon
development branch. This does not run database migrations.

```bash
docker compose -f docker-compose.development.yaml up --build
```

Open the frontend at http://localhost:8080, backend API docs at
http://localhost:8000/docs, and chat API docs at http://localhost:8001/docs.
Stop the stack with `Ctrl+C` or `docker compose -f docker-compose.development.yaml down`.

## Hetzner and Mac

Use the same `docker compose` commands on Hetzner Ubuntu and Docker Desktop for
Apple silicon. The images support both x86-64 and ARM64; Docker builds each
service for the host architecture. Ports are bound to loopback, so configure
your host reverse proxy to use ports 8000, 8001, 8003, and 8080. RabbitMQ
management is available on the host at 127.0.0.1:15672 (use an SSH tunnel to
access it remotely).

For production, set `VUE_APP_BACKEND_URL`, `VUE_APP_CHAT_HTTP_URL`, and
`VUE_APP_CHAT_WS_URL` in `.env` to the public API URLs, and set `BASE_URL` and
`FRONTEND_BASE_URL` to your public site URLs before building. Frontend URLs are
compiled into the image, so rebuild it after changing them:

```bash
docker compose up --build -d frontend
```

## Service Documentation

- [backend/README.md](backend/README.md)
- [chat-room/README.md](chat-room/README.md)
- [notifications/README.md](notifications/README.md)
- [frontend/README.md](frontend/README.md)
- [landing-service/README.md](landing-service/README.md)


## Contributing

1. Create a feature branch.
2. Keep changes scoped to one service when possible.
3. Add or update tests and docs for behavioral changes.
4. Open a pull request with a clear summary.

## License

GrainTrade is available under a **dual-license model**:

### 1. **Open Source License (AGPL v3)**
Free to use, modify, and distribute under the GNU Affero General Public License v3.0.
See [LICENSE](LICENSE) for full terms.

- ✅ Self-hosted deployments
- ✅ Internal use and forks (with source sharing for network use)
- ✅ Non-commercial projects

### 2. **Commercial License**
For businesses and teams that want proprietary use without copyleft obligations.

- 💼 SaaS deployments with competitive modifications
- 💼 Proprietary integrations
- 💼 Closed-source derivatives

[Learn more about commercial licensing](COMMERCIAL_LICENSE.md)

## Contact

- **License Inquiry**: kivaschenko@protonmail.com (subject: "Commercial License")
- Email: kivaschenko@protonmail.com
- Issues: https://github.com/kivaschenko/graintrade-info/issues/new
