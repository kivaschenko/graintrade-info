Use this on Fedora.

## 1. Stop and remove Caddy
```bash
sudo systemctl disable --now caddy
sudo dnf remove -y caddy
sudo rm -f /etc/caddy/Caddyfile
sudo rm -rf /var/lib/caddy /var/log/caddy
```

Check ports 80/443 are free:
```bash
sudo ss -tulpn | grep -E ':80|:443'
```

## 2. Install nginx
```bash
sudo dnf install -y nginx
sudo systemctl enable --now nginx
```

## 3. Open firewall
```bash
sudo firewall-cmd --permanent --add-service=http
sudo firewall-cmd --permanent --add-service=https
sudo firewall-cmd --reload
```

## 4. Configure nginx for `graintrade.info`
Create:
```bash
sudo nano /etc/nginx/conf.d/graintrade.info.conf
```

Put:
```nginx
server {
    listen 80;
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
```

## 5. Test and reload nginx
```bash
sudo nginx -t
sudo systemctl reload nginx
```

## 6. Verify frontend container
Your frontend should be reachable locally on port 8080:
```bash
curl -I http://127.0.0.1:8080
```

If not, start the frontend container and ensure it exposes port 8080.

## 7. Add HTTPS with Let’s Encrypt
Install certbot:
```bash
sudo dnf install -y certbot python3-certbot-nginx
```

Issue cert:
```bash
sudo certbot --nginx -d graintrade.info -d www.graintrade.info
```

## 8. Final checks
```bash
curl -I http://graintrade.info
curl -I https://graintrade.info
```

Browser:
- `https://graintrade.info`

## Important
If nginx gives `502 Bad Gateway`, usually one of these is wrong:

- frontend container not running
- frontend not listening on `127.0.0.1:8080`
- firewall/SELinux issue

If you want, I can give you the **full production nginx config** for:
- `graintrade.info` → frontend
- `api.graintrade.info` → backend
- `chat.graintrade.info` → chat/websocket

Setting up environment — Clone repository kivaschenko/graintrade-info

Use this nginx setup.

## 1. Frontend: `graintrade.info`
`/etc/nginx/conf.d/graintrade.info.conf`
```nginx
server {
    listen 80;
    listen [::]:80;
    server_name graintrade.info www.graintrade.info;

    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name graintrade.info www.graintrade.info;

    ssl_certificate /etc/letsencrypt/live/graintrade.info/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/graintrade.info/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 2. API: `api.graintrade.info`
`/etc/nginx/conf.d/api.graintrade.info.conf`
```nginx
server {
    listen 80;
    listen [::]:80;
    server_name api.graintrade.info;

    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name api.graintrade.info;

    ssl_certificate /etc/letsencrypt/live/api.graintrade.info/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/api.graintrade.info/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 3. Chat: `chat.graintrade.info`
`/etc/nginx/conf.d/chat.graintrade.info.conf`
```nginx
server {
    listen 80;
    listen [::]:80;
    server_name chat.graintrade.info;

    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name chat.graintrade.info;

    ssl_certificate /etc/letsencrypt/live/chat.graintrade.info/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/chat.graintrade.info/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /ws/ {
        proxy_pass http://127.0.0.1:8001/ws/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 4. Get certificates
After DNS for all 3 domains points to the server:
```bash
sudo certbot certonly --nginx -d graintrade.info -d www.graintrade.info
sudo certbot certonly --nginx -d api.graintrade.info
sudo certbot certonly --nginx -d chat.graintrade.info
```

If nginx plugin is still broken, use:
```bash
sudo certbot certonly --webroot -w /usr/share/nginx/html -d graintrade.info -d www.graintrade.info
sudo certbot certonly --webroot -w /usr/share/nginx/html -d api.graintrade.info
sudo certbot certonly --webroot -w /usr/share/nginx/html -d chat.graintrade.info
```

## 5. Rebuild frontend with HTTPS endpoints
Set frontend env to:
```env
VUE_APP_BACKEND_URL=https://api.graintrade.info
VUE_APP_CHAT_HTTP_URL=https://chat.graintrade.info
VUE_APP_CHAT_WS_URL=wss://chat.graintrade.info/ws
```

Then rebuild frontend.

## 6. Reload nginx
```bash
sudo nginx -t
sudo systemctl reload nginx
```

## 7. Check
```bash
curl -I https://graintrade.info
curl -I https://api.graintrade.info/health
curl -I https://chat.graintrade.info/health
```

If you want, I can also give you a **single combined step-by-step deployment order** so you do it without guessing.