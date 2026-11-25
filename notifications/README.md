# Notifications Worker

This service consumes application events from RabbitMQ and delivers email,
Telegram, and Viber notifications. It runs as a background worker; it does not
serve an HTTP API.

## Deployment

Configure the project root `.env` file as described in the main
[deployment instructions](../README.md), then start the worker from the
repository root:

```bash
docker compose up --build -d notifications
docker compose logs -f notifications
```

The worker connects to Neon PostgreSQL, RabbitMQ, and Valkey through the
private Compose network. Valkey speaks the Redis protocol, so the existing
Python Redis client and `redis://` URL scheme are used for cache connections.
The optional Prometheus metrics listener uses port 9108 inside the container
and is not published to the host.

## Notification settings

Set the following optional values in the root `.env` file to enable delivery:

- Email: `ENABLE_EMAIL=true`, `EMAIL_FROM`, `MAILTRAP_HOST`,
  `MAILTRAP_PORT`, `MAILTRAP_USER`, and `MAILTRAP_PASS`
- Telegram: `ENABLE_TELEGRAM=true`, `TELEGRAM_TOKEN`, and
  `TELEGRAM_CHANNEL_ID`
- Viber: `ENABLE_VIBER=true` and `VIBER_TOKEN`

Inspect worker output with `docker compose logs notifications`.
