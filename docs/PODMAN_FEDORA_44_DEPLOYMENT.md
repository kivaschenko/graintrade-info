# Podman Deployment on Fedora 44

## Why This Deployment File Exists

`docker-compose.yaml` remains the local-development file. It bind-mounts source directories and exposes infrastructure ports, which is useful during development but unsuitable for a Fedora production host.

`podman-compose.production.yaml` is the production definition. It has no source bind mounts, retains Redis and RabbitMQ data in named volumes, and publishes application ports only on `127.0.0.1` for the host Apache reverse proxy.

Podman itself does not implement Compose. `podman compose` delegates to an installed provider. The earlier error means Podman works, but the provider is absent.

## One-Time Fedora Setup

Run as root:

```bash
dnf install -y podman podman-compose
loginctl enable-linger kivaschenko
```

Verify the provider for the deployment user:

```bash
sudo -iu kivaschenko podman-compose --version
sudo -iu kivaschenko podman info --format '{{.Host.Security.Rootless}}'
```

The second command must print `true`. Do not mix rootful and rootless commands: images, containers, networks, and volumes are separate stores.

## Prepare Secrets

Create a root-owned environment file outside the repository. This is used only for Compose variable interpolation and must not be committed.

```bash
sudo install -d -m 700 -o kivaschenko -g kivaschenko /home/kivaschenko/.config/graintrade
sudo install -m 600 -o kivaschenko -g kivaschenko /dev/null /home/kivaschenko/.config/graintrade/compose.env
sudoedit /home/kivaschenko/.config/graintrade/compose.env
```

Add strong, unique values:

```env
RABBITMQ_USER=graintrade
RABBITMQ_PASS=replace-with-a-long-random-password
```

Keep service-specific database credentials in the existing `backend/.env`, `chat-room/.env`, and `notifications/.env` files, with mode `600` and owner `kivaschenko`.

## Build and Start

As `kivaschenko`, from the repository root:

```bash
set -a
source /home/kivaschenko/.config/graintrade/compose.env
set +a
podman-compose -f podman-compose.production.yaml config
podman-compose -f podman-compose.production.yaml up -d --build
podman ps
```

The shell variables are needed because `podman-compose` interpolates them before containers start. Test the local-only endpoints from the Fedora host:

```bash
curl -f http://127.0.0.1:8000/health
curl -f http://127.0.0.1:8001/health
curl -f http://127.0.0.1:8002/health
curl -f http://127.0.0.1:8003/health
```

Apache should proxy to these loopback addresses. Do not publish Redis (`6379`) or AMQP (`5672`) to the internet. RabbitMQ management is reachable only from the host at `http://127.0.0.1:15672`; use an SSH tunnel when remote access is needed.

## Start on Boot

Install the supplied user service:

```bash
install -D -m 644 systemd/graintrade-compose.service \
  /home/kivaschenko/.config/systemd/user/graintrade-compose.service
systemctl --user daemon-reload
systemctl --user enable --now graintrade-compose.service
systemctl --user status graintrade-compose.service --no-pager
```

Before starting through systemd, make the interpolation values available to the unit:

```bash
mkdir -p /home/kivaschenko/.config/systemd/user/graintrade-compose.service.d
cat > /home/kivaschenko/.config/systemd/user/graintrade-compose.service.d/secrets.conf <<'EOF'
[Service]
EnvironmentFile=/home/kivaschenko/.config/graintrade/compose.env
EOF
systemctl --user daemon-reload
systemctl --user restart graintrade-compose.service
```

After a repository update, run `systemctl --user restart graintrade-compose.service`. Inspect failures with:

```bash
journalctl --user -u graintrade-compose.service -e --no-pager
podman ps -a
podman logs graintrade_backend_1
```

## SELinux and Apache

This production file uses named Podman volumes, so no source-tree bind mounts need `:Z` relabeling. If a future service needs a host bind mount, append `:Z` to its mount declaration so Podman assigns a private SELinux label.

Allow Apache to connect to Podman-published loopback ports:

```bash
sudo setsebool -P httpd_can_network_connect 1
sudo httpd -t
sudo systemctl reload httpd
```

## Next Refactoring Step

The Compose provider is a migration bridge. For a fully native Podman deployment, replace this single user service with Quadlet `.container`, `.network`, and `.volume` units. Do that after the current stack is stable; it requires one unit per service and explicit dependencies, while this file gives the same rootless operational model immediately.