# Nginx Reverse Proxy on Ubuntu 26.04

This guide configures Nginx on the Ubuntu host in front of the Docker Compose
services. Nginx accepts public traffic on ports 80 and 443 and proxies it to
services bound to the host's loopback interface.

The examples use:

| Hostname | Upstream |
|---|---|
| `graintrade.info`, `www.graintrade.info` | Frontend, `127.0.0.1:8080` |
| `api.graintrade.info` | Backend, `127.0.0.1:8000` |
| `chat.graintrade.info` | Chat API and WebSocket, `127.0.0.1:8001` |
| `home.graintrade.info`, `faq.graintrade.info` | Landing service, `127.0.0.1:8003` |

## 1. Point DNS to the server

Create `A` records for `graintrade.info`, `www.graintrade.info`,
`api.graintrade.info`, `chat.graintrade.info`, `home.graintrade.info`, and
`faq.graintrade.info`, pointing to the server's public IPv4 address. Add
`AAAA` records only if the server is reachable over IPv6. Allow DNS time to
propagate before requesting TLS certificates.

## 2. Open the public web ports

Allow TCP ports 80 and 443 in both the server firewall and any provider-level
firewall. Keep SSH access allowed before changing UFW rules:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw status
```

If UFW is inactive, enable it only after confirming the SSH rule is in place:

```bash
sudo ufw enable
```

Do not open Docker's application ports 8000, 8001, 8003, or 8080 to the
Internet. The Compose file binds these ports to `127.0.0.1`; host Nginx can
reach them locally.

## 3. Configure the production URLs and start the application

In the project `.env`, use public HTTPS URLs. The frontend values are compiled
into the frontend image, so rebuild it after changing them:

```env
BASE_URL=https://graintrade.info
FRONTEND_BASE_URL=https://graintrade.info
VUE_APP_BACKEND_URL=https://api.graintrade.info
VUE_APP_CHAT_HTTP_URL=https://chat.graintrade.info
VUE_APP_CHAT_WS_URL=wss://chat.graintrade.info/ws
```

From the project directory, start or update the services:

```bash
docker compose up --build -d frontend backend notifications
docker compose ps
curl -I http://127.0.0.1:8080
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8001/health
```

If you normally run Docker with `sudo`, use it for these Compose commands too.
The host ports in `docker-compose.yaml` should remain bound to `127.0.0.1`;
do not change them to public bindings for this setup.

## 4. Install Nginx

Ubuntu uses `apt` and the `sites-available` / `sites-enabled` layout:

```bash
sudo apt update
sudo apt install -y nginx
sudo systemctl enable --now nginx
```

## 5. Add the HTTP reverse-proxy sites

Create a site file:

```bash
sudo nano /etc/nginx/sites-available/graintrade
```

Add the following configuration. It serves the main site, API, chat, and
landing service over HTTP initially so Nginx can be tested and Certbot can
validate the domains:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name graintrade.info www.graintrade.info;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

server {
    listen 80;
    listen [::]:80;
    server_name api.graintrade.info;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

server {
    listen 80;
    listen [::]:80;
    server_name chat.graintrade.info;

    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /ws/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
        proxy_buffering off;
    }
}

server {
    listen 80;
    listen [::]:80;
    server_name home.graintrade.info faq.graintrade.info;

    location / {
        proxy_pass http://127.0.0.1:8003;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Enable the site and validate it before reloading:

```bash
sudo ln -s /etc/nginx/sites-available/graintrade /etc/nginx/sites-enabled/graintrade
sudo nginx -t
sudo systemctl reload nginx
```

Confirm that the HTTP hostnames reach the correct services before continuing:

```bash
curl -I http://graintrade.info
curl http://api.graintrade.info/health
curl http://chat.graintrade.info/health
curl -I http://home.graintrade.info
curl -I http://faq.graintrade.info
```

## 6. Enable HTTPS and HTTP-to-HTTPS redirects

Use the Certbot snap instructions for Nginx on Linux:

```bash
sudo snap install core
sudo snap refresh core
sudo snap install --classic certbot
sudo ln -s /snap/bin/certbot /usr/local/bin/certbot
```

Request one certificate covering all configured hostnames:

```bash
sudo certbot --nginx --redirect \
  -d graintrade.info \
  -d www.graintrade.info \
  -d api.graintrade.info \
  -d chat.graintrade.info \
  -d home.graintrade.info \
  -d faq.graintrade.info
```

Certbot configures HTTPS and redirects HTTP requests to HTTPS. It also sets up
certificate renewal.

## 7. Verify routing, TLS, and renewal

```bash
sudo nginx -t
sudo systemctl status nginx --no-pager
curl -I http://graintrade.info
curl -I https://graintrade.info
curl https://api.graintrade.info/health
curl https://chat.graintrade.info/health
curl -I https://home.graintrade.info
curl -I https://faq.graintrade.info
sudo certbot renew --dry-run
```

HTTP requests should redirect to HTTPS. The `www` hostname currently serves
the same frontend as `graintrade.info`; it is not configured to redirect to
the apex hostname. If a single canonical hostname is desired, add that
redirect separately after Certbot has issued the certificate.

The public browser URLs should be:

- `https://graintrade.info`
- `https://api.graintrade.info`
- `https://chat.graintrade.info`
- `https://home.graintrade.info`
- `https://faq.graintrade.info`

## Troubleshooting

- **Nginx returns 502:** Check `docker compose ps`, container logs, and the
  local upstream with `curl -I http://127.0.0.1:8080` (or port 8000/8001).
- **Certbot validation fails:** Confirm each hostname resolves to this server,
  ports 80/443 are open at both firewall layers, and the HTTP site loads.
- **Frontend loads but API/chat requests fail:** Check the `VUE_APP_*` values
  in `.env`, rebuild the frontend, then inspect the browser console and
  network requests. WebSocket URLs must use `wss://` over HTTPS.
- **Domain shows the Nginx welcome page:** Check that the site symlink exists,
  the `server_name` matches the requested hostname, and `nginx -t` succeeds.

References:

- [Ubuntu Server: Install Nginx](https://ubuntu.com/server/docs/how-to/web-services/install-nginx/)
- [Certbot: Nginx on Linux (Snap)](https://certbot.eff.org/instructions?ws=nginx&os=snap)
