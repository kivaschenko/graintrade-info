# Installation PostgrSQL 18 + PostGIS on Fedora 43
 To install PostgreSQL 18 with PostGIS on Fedora, you should
use the official PostgreSQL yum repository as the Fedora modular stream might have an older version. 

## Step 1: Add the PostgreSQL Yum Repository 
First, you need to add the external PostgreSQL repository to your system to access the specific version 18 packages. (The exact URL for the latest Fedora version, e.g., F-43, will be on the PostgreSQL download page, the following is an example format): 
```bash
sudo dnf install -y https://download.postgresql.org
```
If you encounter a conflict with the stock Fedora PostgreSQL module, you may need to disable the default Fedora module first: 
```bash
sudo dnf -y module disable postgresql
```

## Step 2: Install PostgreSQL 18 and PostGIS 
With the repository in place, you can install the server packages for PostgreSQL 18 and the PostGIS extension: 
```bash
sudo dnf install -y postgresql18-server postgresql18-contrib postgis35_18
```
(Note: The PostGIS package name format may vary slightly, but generally follows postgis[version]_[pgversion]. The above assumes version 3.5 of PostGIS for PostgreSQL 18).

## Step 3: Initialize the Database and Start the Service 
The PostgreSQL server requires initialization of its data directory before it can be started. 
```bash
# Initialize the database
sudo /usr/pgsql-18/bin/postgresql-18-setup initdb

# Enable the PostgreSQL service to start at boot
sudo systemctl enable postgresql-18

# Start the PostgreSQL service
sudo systemctl start postgresql-18
```
## Step 4: Configure and Access the Database
A default postgres user is created during installation. Switch to this user to access the psql shell: 
```bash
sudo -u postgres psql
```
From within the psql prompt, you can perform administrative tasks like creating new users and databases. 
## Step 5: Enable the PostGIS Extension in a Database 
Once you have created a database (e.g., mydb), you can enable the PostGIS extension within that specific database. 
```bash
# Exit the psql shell if you are in it (use \q)
\q

# Connect to your new database as the postgres user
sudo -u postgres psql -d mydb

# Enable the PostGIS extension
CREATE EXTENSION postgis;

# Verify the installation (optional)
SELECT PostGIS_full_version();

# Exit psql
\q
```
Your PostgreSQL 18 installation is now ready with PostGIS support. For further configuration, refer to the Fedora Docs on PostgreSQL or the official PostgreSQL documentation. 

Useful links:
- https://docs.fedoraproject.org/en-US/quick-docs/postgresql/

Grant permissions if get  ERROR:  permission denied for table tarifs SQL state: 42501.
This is a classic PostgreSQL permissions issue, not an SELinux problem.

When you run `GRANT ALL PRIVILEGES ON DATABASE graindb TO grainuser`, you are only granting permission to **connect** to the database itself [1.1.1, 1.2.3]. This does not automatically grant rights to the internal objects (schemas, tables, or sequences) contained within that database [1.1.1]. Because PostgreSQL has a strict security model, you must explicitly grant access to those specific objects [1.1.1, 1.3.2].

### The Solution

You need to grant `USAGE` on the schema and then `SELECT`, `INSERT`, etc., on the tables and sequences [1.1.3, 1.2.4]. Run these commands as the `postgres` superuser (or the owner of the tables) while connected to the `graindb` database [1.1.3].

#### 1. Grant Schema Usage

The user needs permission to "enter" the `public` schema [1.1.3].

```sql
GRANT USAGE ON SCHEMA public TO grainuser;

```

#### 2. Grant Table Permissions

To allow the user to read and modify existing data, run:

```sql
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO grainuser;

```

*(If you want them to have full control, including the ability to alter table structures, you can use `GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO grainuser;`)* [1.1.3, 1.2.3].

#### 3. Grant Sequence Permissions

If your tables use `SERIAL` or `IDENTITY` columns, they rely on sequences [1.1.2]. Without these permissions, the user might get errors when trying to insert new records [1.1.3, 1.2.4].

```sql
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO grainuser;

```

---

### Important: Handling Future Tables

The commands above only affect **existing** tables [1.2.3]. If your application creates new tables in the future, `grainuser` will likely face "permission denied" errors again [1.2.3]. To prevent this, set **Default Privileges** so that any new table created by the owner (likely the `postgres` user) automatically grants permissions to `grainuser` [1.1.3, 1.2.3]:

```sql
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO grainuser;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO grainuser;

```

### Why it isn't SELinux

If SELinux were blocking this, you would typically see connection errors (e.g., "Connection refused" or "Could not connect to server") or log messages related to system sockets/files [1.3.1]. Since your pgAdmin can successfully connect and list the table names/metadata, the network and authentication layers are working perfectly. The `42501` error is strictly an internal PostgreSQL authorization check [1.3.1, 1.3.2].

To answer your question directly: **It depends on how those objects were created and what they do.**

Here is the breakdown for Views and Functions:

### 1. Views

* **Do you need to grant access?** Yes.
* **How it works:** In PostgreSQL, a `VIEW` is treated like a table for permission purposes. If you ran `GRANT SELECT ON ALL TABLES...` as I suggested in the previous step, **it usually includes Views automatically** because they are considered "relations" [1.4.1].
* **The Catch:** Even if you grant `SELECT` on the View, the user **also** needs `USAGE` permission on the schema containing the tables that the View relies on. If the user does not have permission to read the underlying tables, they may still get a permission error when trying to query the View, unless the View is using `SECURITY DEFINER` (which executes with the owner's privileges) [1.1.3, 1.3.2].

### 2. Functions

* **Do you need to grant access?** Often, **no**, because `EXECUTE` permission on functions is granted to `PUBLIC` by default in PostgreSQL [1.1.1, 1.3.2].
* **The Exception:** If you or your security policy revoked `PUBLIC` access to functions (which is a common hardening step), you will need to manually grant access [1.3.2, 1.4.2]:
```sql
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO grainuser;

```


* **Important Note:** If your function performs internal actions (like reading from a table), it must either be owned by a user who has access to those tables, or be marked as `SECURITY DEFINER` [1.3.2]. If the function is a standard `SECURITY INVOKER` (the default), `grainuser` must have permission to access the underlying tables inside the function as well [1.1.3, 1.3.2].

---

### Summary Checklist

If `grainuser` still cannot access your data, run these commands as the `postgres` superuser while connected to `graindb`:

| Object Type | Command |
| --- | --- |
| **Tables & Views** | `GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO grainuser;` |
| **Sequences** | `GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO grainuser;` |
| **Functions** | `GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO grainuser;` |

**Pro Tip:** If you want to make sure your user has permission for any future objects you create, use the `ALTER DEFAULT PRIVILEGES` command for each type [1.4.2]:

```sql
-- For Tables and Views
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO grainuser;

-- For Functions
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO grainuser;

-- For Sequences
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO grainuser;

```

Yes, it makes perfect sense and is actually considered **best practice** in PostgreSQL to create a dedicated user and then make that user the **owner** of the database [1.3.1].

This approach is superior because it inherently grants the user full control over the objects within their own database without needing to be a superuser [1.1.1, 1.1.2]. It keeps your application isolated and secure [1.3.1].

### Why this is better

1. **Automatic Permissions:** As the owner, the user automatically has all privileges on the objects they create [1.2.3]. They won't run into "permission denied" errors when creating tables, indexes, or functions [1.2.3].
2. **Clean Separation:** You avoid mixing your application's database objects with the default `postgres` superuser account [1.3.1].
3. **Security:** Your application connects with a user that only has access to its own database, minimizing the blast radius if your application's credentials are ever compromised [1.3.1].

---

### How to do it (The Recommended Workflow)

Instead of using the `postgres` superuser to create the tables, you set the user as the owner from the very beginning.

#### 1. Create the user and the database

Run these commands as the `postgres` superuser:

```sql
-- Create the user
CREATE USER grainuser WITH PASSWORD 'somepassword';

-- Create the database and assign ownership
CREATE DATABASE graindb OWNER grainuser;

```

#### 2. Seed the `init.sql` as the new user

Now that `grainuser` owns the database, you don't need to use `sudo -u postgres`. You can connect directly as `grainuser` to run your script. Since `grainuser` is the owner, it will have all the necessary permissions to create the tables, schemas, and default values defined in your `init.sql` [1.2.3].

Run this from your terminal:

```bash
psql -d graindb -U grainuser -f /tmp/init.sql

```

*(You will be prompted for `grainuser`'s password.)*

### A Note on the `public` Schema

By default, the `public` schema is owned by the superuser (`postgres`). When you create tables inside it, they will be owned by `grainuser`, but the `public` schema itself remains owned by `postgres` [1.2.3].

This is usually fine. However, if you want `grainuser` to have complete ownership of the entire database structure, including the schema itself, you can perform one extra step as the **`postgres` superuser** after creating the database:

```sql
-- Connect to graindb as postgres, then run:
ALTER SCHEMA public OWNER TO grainuser;

```

With this setup, your application is much more robust, and you will rarely (if ever) need to worry about manual `GRANT` commands again because your application user will inherently own everything it creates.

It looks like you are mixing up two different concepts: **Database Roles** (PostgreSQL users) and **System Users** (Linux/Fedora users).

The error `sudo: unknown user grainuser` happens because there is no OS-level user named `grainuser` on your Fedora system [1.3.1]. You only created a **database role** within PostgreSQL [1.4.3].

Here is how to fix this and successfully run your script.

---

### Step 1: Fix the Database Authentication

The "password authentication failed" error means the password you are typing for `grainuser` in PostgreSQL does not match what the database has on record [1.1.1].

Since you are already logged in as `root`, you can bypass the password prompt entirely by using the `postgres` superuser account to reset it [1.1.1, 1.2.1].

1. **Access PostgreSQL as the superuser:**
```bash
sudo -u postgres psql

```


2. **Reset the `grainuser` password:**
```sql
ALTER USER grainuser WITH PASSWORD 'somepassword';

```


*(Replace `'somepassword'` with the actual password you want to use.)*
3. **Exit psql:**
```sql
\q

```



---

### Step 2: Run your `init.sql` script

Now that you have confirmed the password, you don't need to create a Linux user. You can run your script as the `postgres` user, but tell PostgreSQL to run the commands **as if** you were `grainuser` [1.1.1].

**Run this command as `root`:**

```bash
sudo -u postgres psql -d graindb -U grainuser -h localhost -f /tmp/init.sql

```

**Why this works:**

* `sudo -u postgres`: Uses the system's `postgres` account to bypass OS-level permission issues [1.3.1].
* `-d graindb`: Specifies the target database.
* `-U grainuser`: Tells the database to execute the script with the permissions of `grainuser`.
* `-h localhost`: Forces the connection to go through the network stack, which triggers the password prompt (or authentication check) [1.1.1, 1.1.3].
* **When prompted for a password**, enter the new password you just set in Step 1.

---

### Summary of Differences

* **PostgreSQL Role (`grainuser`)**: This lives inside the database. It is what you use for `SELECT`, `INSERT`, and connection credentials [1.4.3].
* **System User (`grainuser`)**: This would be a user account created with `useradd` on Fedora. You **do not need this** to run your database script.

If you still get an authentication error, double-check your `pg_hba.conf` file (usually in `/var/lib/pgsql/data/`) to ensure that `localhost` connections are allowed to use `md5` or `scram-sha-256` authentication [1.1.1, 1.2.3].

---

# Add certicate for ssl connection
On Fedora 44 with PostgreSQL 18, use a PostgreSQL connection URL with `sslmode`. Fedora 44 provides PostgreSQL 18 in its default packages. <citation src="3"></citation>

The recommended production format is:

```text
postgresql://DB_USER:DB_PASSWORD@db.example.com:5432/DB_NAME?sslmode=verify-full&sslrootcert=/path/to/root.crt
```

`verify-full` encrypts the connection, verifies the server certificate, and confirms that the hostname in the URL matches the certificate. <citation src="8"></citation>

## 1. Install and initialize PostgreSQL

On the Hetzner VPS:

```bash
sudo dnf install -y postgresql-server postgresql-contrib openssl
sudo postgresql-setup --initdb
sudo systemctl enable --now postgresql
```

Check the version:

```bash
psql --version
```

Fedora’s PostgreSQL setup requires initialization and then enabling and starting the service. <citation src="3"></citation>

## 2. Create a database user and database

```bash
sudo -u postgres psql
```

Inside `psql`:

```sql
CREATE USER app_user WITH PASSWORD 'replace-with-a-long-random-password';
CREATE DATABASE app_db OWNER app_user;
\q
```

## 3. Create a server certificate

Use a DNS name such as `db.graintrade.info`. The hostname in the certificate must match the hostname used in your connection URL.

Create a private certificate authority:

```bash
sudo mkdir -p /var/lib/pgsql/18/ssl
sudo chown postgres:postgres /var/lib/pgsql/18/ssl
cd /var/lib/pgsql/18/ssl

sudo -u postgres openssl genrsa -out rootCA.key 4096
sudo -u postgres openssl req -x509 -new -nodes \
  -key rootCA.key \
  -sha256 -days 3650 \
  -out rootCA.crt \
  -subj "/CN=PostgreSQL Root CA"
```

Create a server key and certificate request:

```bash
sudo -u postgres openssl genrsa -out server.key 2048

sudo -u postgres openssl req -new \
  -key server.key \
  -out server.csr \
  -subj "/CN=db.graintrade.info"
```

Create a SAN configuration file:

```bash
sudo tee /var/lib/pgsql/18/ssl/server.ext > /dev/null <<'EOF'
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
subjectAltName=DNS:db.graintrade.info
EOF
```

Sign the server certificate:

```bash
sudo -u postgres openssl x509 -req \
  -in server.csr \
  -CA rootCA.crt \
  -CAkey rootCA.key \
  -CAcreateserial \
  -out server.crt \
  -days 825 \
  -sha256 \
  -extfile server.ext
```

Set permissions:

```bash
sudo chown -R postgres:postgres /var/lib/pgsql/18/ssl
sudo chmod 600 /var/lib/pgsql/18/ssl/server.key
sudo chmod 644 /var/lib/pgsql/18/ssl/server.crt
sudo chmod 644 /var/lib/pgsql/18/ssl/rootCA.crt
```

Keep `rootCA.key` private. Copy only `rootCA.crt` to the client machine.

## 4. Enable SSL in PostgreSQL

Find the active configuration files:

```bash
sudo -u postgres psql -tAc "SHOW config_file;"
sudo -u postgres psql -tAc "SHOW hba_file;"
```

On Fedora, they are commonly under:

```text
/var/lib/pgsql/18/data/
```

Edit `postgresql.conf`:

```bash
sudo nano /var/lib/pgsql/18/data/postgresql.conf
```

Set:

```conf
listen_addresses = '*'

ssl = on
ssl_cert_file = '/var/lib/pgsql/18/ssl/server.crt'
ssl_key_file = '/var/lib/pgsql/18/ssl/server.key'
ssl_min_protocol_version = 'TLSv1.2'
```

Edit `pg_hba.conf`:

```bash
sudo nano /var/lib/pgsql/18/data/pg_hba.conf
```

Add a rule allowing only your application server or client IP:

```conf
hostssl    app_db    app_user    YOUR_CLIENT_IP/32    scram-sha-256
```

For example:

```conf
hostssl    app_db    app_user    203.0.113.25/32    scram-sha-256
```

`hostssl` requires SSL/TLS for that connection rule. Do not use `0.0.0.0/0` unless you deliberately want to allow every IPv4 address.

Restart PostgreSQL:

```bash
sudo systemctl restart postgresql
```

Check it:

```bash
sudo systemctl status postgresql
```

## 5. Open the Hetzner and Fedora firewalls

On the VPS:

```bash
sudo firewall-cmd --permanent --add-service=ssh
sudo firewall-cmd --permanent \
  --add-rich-rule='rule family="ipv4" source address="YOUR_CLIENT_IP/32" port port="5432" protocol="tcp" accept'
sudo firewall-cmd --reload
```

Also add a Hetzner Cloud Firewall rule for TCP port `5432` restricted to the same client IP. Do not open PostgreSQL to all sources.

## 6. Copy the CA certificate to the client

From your local computer:

```bash
scp root@YOUR_SERVER_IP:/var/lib/pgsql/18/ssl/rootCA.crt .
```

If direct root access is disabled, copy it first to a readable temporary location:

```bash
sudo cp /var/lib/pgsql/18/ssl/rootCA.crt /tmp/rootCA.crt
sudo chmod 644 /tmp/rootCA.crt
```

Then:

```bash
scp youruser@YOUR_SERVER_IP:/tmp/rootCA.crt .
```

Install the PostgreSQL client on Fedora:

```bash
sudo dnf install -y postgresql
```

Test the connection:

```bash
psql "postgresql://app_user:YOUR_PASSWORD@db.example.com:5432/app_db?sslmode=verify-full&sslrootcert=/absolute/path/rootCA.crt"
```

The hostname `db.example.com` must resolve to the VPS and must match the certificate’s SAN.

## Connection URL options

For testing encryption only:

```text
postgresql://app_user:YOUR_PASSWORD@db.example.com:5432/app_db?sslmode=require
```

For production certificate and hostname verification:

```text
postgresql://app_user:YOUR_PASSWORD@db.example.com:5432/app_db?sslmode=verify-full&sslrootcert=/absolute/path/rootCA.crt
```

`require` encrypts traffic but does not protect against connecting to an impersonating server. `verify-full` is the preferred mode when you control the CA certificate and DNS name. <citation src="8"></citation>

Verify that the session uses SSL:

```bash
psql "postgresql://app_user:YOUR_PASSWORD@db.example.com:5432/app_db?sslmode=verify-full&sslrootcert=/absolute/path/rootCA.crt" \
  -c "\conninfo"
```

You should see output indicating that the connection uses SSL/TLS.

---

# Roadmap: Connect FastAPI + microservices (Docker/Podman Compose, separate VPS) to this PostgreSQL server

Target topology: PostgreSQL 18 + PostGIS runs alone on **VPS A** (this guide). FastAPI backend, `chat-room`, `data-pipeline`, `cron_services`, etc. run as containers via `docker compose` / `podman-compose` on **VPS B**. All traffic between them crosses the public internet (or a private network, if Hetzner vSwitch/Cloud Network is used), so it must be encrypted and locked down by IP.

```mermaid
flowchart LR
    subgraph VPS_B["VPS B — app containers"]
        api[FastAPI backend]
        chat[chat-room]
        pipe[data-pipeline]
        cron[cron_services]
    end
    subgraph VPS_A["VPS A — PostgreSQL 18 + PostGIS"]
        pg[(db.graintrade.info :5432)]
    end
    api -- "sslmode=verify-full" --> pg
    chat -- "sslmode=verify-full" --> pg
    pipe -- "sslmode=verify-full" --> pg
    cron -- "sslmode=verify-full" --> pg
```

## Roadmap checklist

1. **Network path between VPS A and VPS B**
   - Cheapest/simplest: connect over each VPS's public IP, protected by TLS + firewall allow-listing (steps below).
   - More private option: put both VPS in a [Hetzner Cloud Network](https://docs.hetzner.com/cloud/networks/) (a private vSwitch). Then Postgres never needs to listen on a public interface for app traffic — use the private IP in `DATABASE_URL` and in `pg_hba.conf`, and only keep SSH exposed publicly. Recommended if both VPS are in the same Hetzner project/location.

2. **DNS**
   - Keep `db.graintrade.info` (or an internal name) pointing at VPS A's IP (public or private, depending on option above). The certificate SAN from Step 3 must match whichever hostname you put in `DATABASE_URL`.

3. **TLS on the server (already covered above)**
   - Reuse the Let's Encrypt certificate from Step 3/4. Because it's publicly trusted, VPS B's containers can connect with `sslmode=verify-full` without shipping any extra CA file into images or volumes.
   - If you use the private Hetzner Network option and can't run the HTTP-01/DNS-01 challenge from VPS A's private IP, certbot still works over the public IP for issuance — the cert is valid regardless of which IP/interface Postgres listens on.

4. **Firewall: allow only VPS B's IP to reach port 5432**
   - Reuse Step 5, but scope both the Hetzner Cloud Firewall rule and the `firewall-cmd` rich rule to VPS B's specific IP (public or private):
     ```bash
     sudo firewall-cmd --permanent \
       --add-rich-rule='rule family="ipv4" source address="VPS_B_IP/32" port port="5432" protocol="tcp" accept'
     sudo firewall-cmd --reload
     ```
   - Add the matching `hostssl` line in `pg_hba.conf` (Step 4) for each application database user, scoped to VPS B's IP — never `0.0.0.0/0`.

5. **Least-privilege database users per microservice**
   - Don't reuse one superuser everywhere. Create one role per microservice (e.g. `backend_user`, `chatroom_user`, `pipeline_user`) and grant only what that service needs (see the `GRANT`/`ALTER DEFAULT PRIVILEGES` section above). This limits blast radius if one container/service is compromised.

6. **Secrets management on VPS B**
   - Do not hardcode `DATABASE_URL` in `docker-compose.yaml`/`docker-compose.prod.yaml`. Use an `.env` file excluded from git (see `backend/.env.prod.example`, `backend/sample_env`) or, better, Docker/Podman secrets:
     ```bash
     # podman secrets example
     printf '%s' "postgresql+asyncpg://backend_user:PASSWORD@db.graintrade.info:5432/graintrade_db?ssl=require" \
       | podman secret create database_url -
     ```
     ```yaml
     services:
       backend:
         secrets:
           - database_url
     secrets:
       database_url:
         external: true
     ```

7. **Set the connection string per service**
   - `backend/app/database.py` reads `DATABASE_URL` and passes it to `asyncpg.create_pool`. asyncpg accepts SSL via the `ssl=` query param or a driver-level `ssl` argument, not libpq's `sslmode`. Practical options:
     - Simplest (encrypt + trust the public CA bundle bundled in the container's base image, e.g. `python:3.x-slim` includes `ca-certificates`):
       ```text
       DATABASE_URL=postgresql://backend_user:PASSWORD@db.graintrade.info:5432/graintrade_db?ssl=require
       ```
     - Full hostname+chain verification (recommended), passing an `ssl.SSLContext` explicitly in code instead of via the URL, since asyncpg's URL parser has limited `sslmode`-style options:
       ```python
       import ssl
       ssl_ctx = ssl.create_default_context()  # uses system CA bundle, verifies hostname + chain
       self.pool = await asyncpg.create_pool(dsn=self.database_url, ssl=ssl_ctx, min_size=10, max_size=10)
       ```
     - For SQLAlchemy-based services (`data-pipeline`, `chat-room` via alembic), the `postgresql+asyncpg://` URL supports `?ssl=true` the same way; verification defaults to the system trust store, which already contains Let's Encrypt's root.
   - Ensure the container's base image has an up-to-date CA bundle (`apt-get install -y ca-certificates` / already present in most `python:*-slim` images) so verification succeeds.

8. **Connection pooling under multiple services**
   - Each microservice keeps its own asyncpg pool (e.g. `min_size=10, max_size=10` in `database.py`). With several services connecting independently, total connections add up quickly against Postgres's `max_connections`. Consider running **PgBouncer** on VPS A (in front of Postgres, still behind the same firewall/TLS rules) once you have more than 2-3 services, and point `DATABASE_URL` at PgBouncer's port instead of Postgres directly.

9. **Verify connectivity from VPS B before deploying containers**
   ```bash
   # from VPS B host, or from inside a one-off container
   psql "postgresql://backend_user:PASSWORD@db.graintrade.info:5432/graintrade_db?sslmode=verify-full" -c "\conninfo"
   ```

10. **Docker vs Podman Compose**
    - `podman-compose` / Podman's native `podman compose` reads the same `docker-compose.yaml` syntax used in this repo, so no changes are needed to the compose files themselves — only to how secrets/env files are supplied (`podman secret`, `--env-file`).
    - Rootless Podman containers get their own network namespace like Docker; outbound connections to VPS A's port 5432 work the same way, no extra host firewall rules needed on VPS B beyond normal egress (which is open by default).

11. **Backups and monitoring**
    - Confirm `pg_dump`/WAL-based backups on VPS A run independently of VPS B's availability.
    - Add a Postgres exporter or the existing `monitoring/` stack to alert if VPS B loses connectivity to VPS A (e.g. firewall misconfiguration, certbot renewal failure causing TLS errors).

12. **Where to put RabbitMQ, and how much VPS B needs**
    - Put RabbitMQ **on VPS B, next to the microservices — not on VPS A with Postgres**. Message-queue traffic (backend/chat-room/notifications/data-pipeline publishing and consuming) is far chattier per-request than DB traffic, so keeping broker + producers/consumers on the same host/network avoids adding a second cross-VPS TLS hop to every message. VPS A stays minimal: just Postgres, PostGIS, and certbot.
    - Reuse `rabbitmq-init/rabbitmq-compose.yaml` as a service block inside VPS B's `docker-compose.prod.yaml` (same `grain-network`) rather than standing it up separately — connect over the internal compose network (e.g. `amqp://rabbitmq:5672`) and drop the public `5672`/`15672` port mappings, or bind them to `127.0.0.1` and reach the management UI over an SSH tunnel.
    - Sizing VPS B (app tier only, now that Postgres is on VPS A): summing the existing `docker-compose.prod.yaml` resource limits (backend 4G, chat-room 3G, notifications 2G, data-pipeline 3.5G, landing-service 2G, frontend 1G) plus Redis (~4G if kept here), RabbitMQ (~1-2G is realistic for moderate throughput — the 4G figure in `docs/SUMMARY.md` assumed RabbitMQ shared a single 64GB box and was generous), and Docker/OS overhead (~3-4G), a comfortable total is **~24-28 GB RAM / 6-7 vCPU**. A Hetzner CPX41 (8 vCPU/16GB) is a tight minimum; CPX51 (16 vCPU/32GB) leaves real headroom for traffic spikes and future services.
    - Set an explicit memory limit on the RabbitMQ container/compose service rather than relying solely on its default 40%-of-host memory high-watermark, so one noisy queue can't starve the other app containers.

13. **Cost-conscious staging for an early-stage startup**
    - Don't pre-split into 2+ servers on day one. Start with **one VPS** (shared-vCPU line, e.g. Hetzner CPX31/CPX41, not the dedicated AX line) running Postgres, Redis, RabbitMQ, and all microservices together. The DB/app split in this roadmap is a *scaling* step — apply it once you actually see resource contention, or once you need the DB isolated for backup/security reasons, not before.
    - When you do split, go to exactly **2 servers (DB vs. everything else)** — that already captures most of the benefit (blast-radius isolation, independent backups). Don't add a third server for RabbitMQ alone; see point 12 above.
    - Scale vertically (resize the VPS) before scaling horizontally (adding servers) — Hetzner resizes take minutes and cost nothing extra until you commit to the bigger plan.
    - Keep everything self-hosted in containers (current setup) instead of managed Postgres/RabbitMQ/Redis add-ons — self-hosting is significantly cheaper while traffic/ops complexity is still low.
    - Leave optional stacks (Prometheus/Grafana/exporters in `docker-compose.prod.yaml`) commented out until there's real production traffic worth monitoring.

ssh-codespace
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMOrrPMRSFowN5vThS7Qu4b+y8xLv2haIgOvJubML4cS codespace@codespaces-36e275

On the Fedora server, run as `root` or with `sudo`:

```bash
sudo chown -R kivaschenko:kivaschenko /home/kivaschenko/.ssh
sudo chmod 700 /home/kivaschenko/.ssh
sudo chmod 600 /home/kivaschenko/.ssh/authorized_keys
sudo restorecon -RFv /home/kivaschenko/.ssh
```

Also ensure the home directory is accessible:

```bash
sudo chmod 755 /home/kivaschenko
```

Then connect:

```bash
ssh kivaschenko@157.180.41.84
```

If `authorized_keys` does not exist, copy your public key:

```bash
ssh-copy-id kivaschenko@157.180.41.84
```

The required permissions are `.ssh = 700` and `authorized_keys = 600`.

Your key permissions are correct. The issue is that SSH does not automatically use the nonstandard key name `id_ed25519_github`.

Run as `kivaschenko`:

```bash
chmod 700 ~/.ssh
chmod 600 ~/.ssh/id_ed25519_github
chmod 644 ~/.ssh/id_ed25519_github.pub
ssh-keygen -y -f ~/.ssh/id_ed25519_github >/dev/null
```

Add the public key to your GitHub account at **Settings → SSH and GPG keys**:

```bash
cat ~/.ssh/id_ed25519_github.pub
```

Then create an SSH config:

```bash
cat > ~/.ssh/config <<'EOF'
Host github.com
    HostName github.com
    User git
    IdentityFile ~/.ssh/id_ed25519_github
    IdentitiesOnly yes
EOF

chmod 600 ~/.ssh/config
```

Test authentication:

```bash
ssh -T git@github.com
```

Expected result:

```text
Hi kivaschenko! You've successfully authenticated, but GitHub does not provide shell access.
```

Then retry:

```bash
git clone git@github.com:kivaschenko/graintrade-info.git
```

If authentication succeeds but cloning still fails, verify that the repository exists under `kivaschenko` and that this GitHub account has access to it.

I’ll check the repository’s PostgreSQL installation notes first, then map the SSL and `10.0.0.0/24` rules to the exact Fedora config files and commands. The key distinction is that PostgreSQL needs both server certificates and matching `pg_hba.conf` rules; changing only one will not enable the two connection paths.

Read , lines 1 to 260

Use PostgreSQL’s `hostssl` rules. This forces SSL for both the laptop and the production Hetzner server.

### 1. Find the active configuration paths

On the PostgreSQL server:

```bash
sudo -u postgres psql -c "SHOW config_file; SHOW hba_file;"
```

Usually PostgreSQL 18 uses:

```text
/var/lib/pgsql/18/data/postgresql.conf
/var/lib/pgsql/18/data/pg_hba.conf
```

### 2. Enable SSL and private-network listening

Edit `postgresql.conf`:

```bash
sudo vi /var/lib/pgsql/18/data/postgresql.conf
```

Set:

```conf
listen_addresses = '10.0.0.1,localhost'
ssl = on
ssl_min_protocol_version = 'TLSv1.2'
password_encryption = 'scram-sha-256'
```

Replace `10.0.0.1` with the private IP address of the PostgreSQL server.

Do not use `listen_addresses = '*'` unless it is required.

### 3. Install the server certificate

PostgreSQL requires a certificate and private key. For production, use a certificate issued by your internal CA or a trusted certificate authority.

Expected files:

```text
/var/lib/pgsql/18/data/server.crt
/var/lib/pgsql/18/data/server.key
```

Set ownership and permissions:

```bash
sudo chown postgres:postgres /var/lib/pgsql/18/data/server.crt
sudo chown postgres:postgres /var/lib/pgsql/18/data/server.key
sudo chmod 644 /var/lib/pgsql/18/data/server.crt
sudo chmod 600 /var/lib/pgsql/1ALTER DATABASE graintrade_db OWNER TO graintrade_user;
ALTER SCHEMA public OWNER TO graintrade_user;

ALTER TABLE public.categories OWNER TO graintrade_user;
ALTER TABLE public.item_telegram_messages OWNER TO graintrade_user;
ALTER TABLE public.items OWNER TO graintrade_user;
ALTER TABLE public.items_users OWNER TO graintrade_user;
ALTER TABLE public.parent_categories OWNER TO graintrade_user;
ALTER TABLE public.payments OWNER TO graintrade_user;
ALTER TABLE public.subscriptions OWNER TO graintrade_user;
ALTER TABLE public.tarifs OWNER TO graintrade_user;
ALTER TABLE public.user_notification_preferences OWNER TO graintrade_user;
ALTER TABLE public.users OWNER TO graintrade_user;8/data/server.key
sudo restorecon -v /var/lib/pgsql/18/data/server.crt /var/lib/pgsql/18/data/server.key
```

For testing only, a self-signed certificate can be generated:

```bash
sudo -u postgres openssl req -new -x509 -nodes \
  -days 365 \
  -newkey rsa:4096 \
  -keyout /var/lib/pgsql/18/data/server.key \
  -out /var/lib/pgsql/18/data/server.crt \
  -subj "/CN=postgres-private"
```

For `verify-full`, the certificate must contain the PostgreSQL server hostname or IP in its SAN field.

### 4. Require SSL in `pg_hba.conf`

Edit:

```bash
sudo vi /var/lib/pgsql/18/data/pg_hba.conf
```

Add rules near the top:

```conf
# Production application server over the Hetzner private network
hostssl  graindb  grainuser  10.0.0.20/32     scram-sha-256

# Maintenance laptop on the private network
hostssl  graindb  maintenance_user  10.0.0.0/24  scram-sha-256
```

Replace:

- `graindb` with your database name
- `grainuser` with the production role
- `maintenance_user` with a separate maintenance role
- `10.0.0.20` with the production server’s private IP

Use separate PostgreSQL users for the application and maintenance access.

The `hostssl` keyword means non-SSL connections are rejected. Do not add equivalent `host` rules afterward, because they would allow unencrypted connections.

Create the maintenance role if needed:

```bash
sudo -u postgres psql
```

```sql
CREATE ROLE maintenance_user LOGIN PASSWORD 'use-a-long-random-password';
GRANT CONNECT ON DATABASE graindb TO maintenance_user;
```

Grant only the required database privileges.

### 5. Open only the private PostgreSQL port

On Fedora:

```bash
sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="10.0.0.0/24" port port="5432" protocol="tcp" accept'
sudo firewall-cmd --reload
```

Do not open port `5432` to `0.0.0.0/0`.

Also restrict PostgreSQL access in the Hetzner firewall to the private network.

### 6. Reload PostgreSQL

```bash
sudo systemctl restart postgresql-18
sudo systemctl status postgresql-18
```

Check that SSL is enabled:

```bash
sudo -u postgres psql -c "SHOW ssl; SHOW listen_addresses;"
```

### 7. Test from both clients

For a basic encrypted connection:

```bash
psql "host=10.0.0.1 port=5432 dbname=graindb user=grainuser sslmode=require"
```

Verify the active SSL connection:

```sql
\conninfo
```

For proper certificate verification, copy the CA certificate to each client and use:

```bash
psql "host=postgres-private.example dbname=graindb user=grainuser sslmode=verify-full sslrootcert=/path/to/ca.crt"
```

`sslmode=require` encrypts traffic but does not verify that you connected to the correct server. `verify-full` is the preferred production setting.

The laptop must actually have a route to `10.0.0.0/24`. If it is outside the Hetzner private network, use a VPN such as WireGuard or Tailscale; a normal local laptop cannot directly reach a Hetzner `10.0.0.x` address.

Yes, making `graintrade_user` the database owner is sensible for this application, but it will not automatically change ownership of tables that were created by `postgres`. I’ll first inventory the current object owners and the app’s likely required tables, then I’ll give you the safest ownership/grant migration.

Ran terminal command:  ssh -o ConnectTimeout=10 [root@62.238.42.20](mailto:root@62.238.42.20) "sudo -u postgres psql -d graintrade_db -P pager=off -c "SELECT n.nspname AS schema_name, c.relname AS object_name, CASE c.relkind WHEN 'r' THEN 'table' WHEN 'p' THEN 'partitioned table' WHEN 'v' THEN 'view' WHEN 'm' THEN 'materialized view' WHEN 'S' THEN 'sequence' ELSE c.relkind::text END AS object_type, pg_get_userbyid(c.relowner) AS owner FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','S') ORDER BY n.nspname, c.relname;""

Yes, for an application database this is a sensible setup. However, changing the database owner alone will **not** change ownership of tables created earlier by `postgres`.

Your inventory shows all application tables are currently owned by `postgres`. Run this on the PostgreSQL server:

```bash
sudo -u postgres psql -d graintrade_db
```

```sql
ALTER DATABASE graintrade_db OWNER TO graintrade_user;
ALTER SCHEMA public OWNER TO graintrade_user;

ALTER TABLE public.categories OWNER TO graintrade_user;
ALTER TABLE public.item_telegram_messages OWNER TO graintrade_user;
ALTER TABLE public.items OWNER TO graintrade_user;
ALTER TABLE public.items_users OWNER TO graintrade_user;
ALTER TABLE public.parent_categories OWNER TO graintrade_user;
ALTER TABLE public.payments OWNER TO graintrade_user;
ALTER TABLE public.subscriptions OWNER TO graintrade_user;
ALTER TABLE public.tarifs OWNER TO graintrade_user;
ALTER TABLE public.user_notification_preferences OWNER TO graintrade_user;
ALTER TABLE public.users OWNER TO graintrade_user;
```

Transfer the application sequences too:

```sql
ALTER SEQUENCE public.categories_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.item_telegram_messages_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.items_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.items_users_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.payments_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.subscriptions_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.tarifs_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.user_notification_preferences_id_seq OWNER TO graintrade_user;
ALTER SEQUENCE public.users_id_seq OWNER TO graintrade_user;
```

Grant existing privileges as a safety net:

```sql
GRANT USAGE ON SCHEMA public TO graintrade_user;
GRANT SELECT, INSERT, UPDATE, DELETE
ON ALL TABLES IN SCHEMA public TO graintrade_user;

GRANT USAGE, SELECT, UPDATE
ON ALL SEQUENCES IN SCHEMA public TO graintrade_user;
```

Do not transfer ownership of PostGIS system objects such as `spatial_ref_sys` or the `tiger` schema.

Going forward, run application migrations and seed scripts as `graintrade_user`, not `postgres`:

```bash
PGPASSWORD='your-password' psql \
  -h 10.0.0.2 \
  -U graintrade_user \
  -d graintrade_db \
  -f seed.sql
```

This prevents future tables from being owned by `postgres` and avoids repeating the permission problem.