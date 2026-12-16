# Deployment Architecture

The root [Docker Compose configuration](../docker-compose.yaml) runs the
application services and the infrastructure they need.

| Service | Role | Host port |
|---|---|---:|
| `frontend` | Vue application served by Nginx | 8080 |
| `backend` | Main FastAPI API | 8000 |
| `chat-room` | Chat API and WebSocket service | 8001 |
| `landing-service` | Marketing pages | 8003 |
| `notifications` | RabbitMQ event consumer | — |
| `subscription-checker` | Daily scheduled database job | — |
| `rabbitmq` | Internal message broker | 15672 management UI |
| `valkey` | Internal Redis-protocol cache | — |

Neon hosts PostgreSQL outside the Compose stack. The `DATABASE_URL` is passed
to the services that use it. RabbitMQ and Valkey use a private Compose network
and persistent named volumes; their data ports are not published to the host.
The RabbitMQ management UI and application ports bind to loopback.

The optional `data-pipeline` Compose profile adds a scheduler and marketplace
worker that reuse RabbitMQ, Valkey, and `DATABASE_URL`. MinIO is not managed by
Compose: configure the existing deployment's internal S3 API endpoint,
credentials, and bucket before starting the profile. See the
[data-pipeline operations guide](../data-pipeline/README.md).

All Python service images use Python 3.14. Docker builds images for the
machine's architecture, so the same Compose file works on Hetzner x86-64
servers and Apple silicon Docker Desktop.

For environment setup, startup, and reverse-proxy configuration, see the
project [deployment instructions](../README.md).
