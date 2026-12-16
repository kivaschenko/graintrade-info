# GrainTrade.info data pipeline

An opt-in Python service for asynchronous collection and staged storage. It
shares the root Compose RabbitMQ and Valkey services and the configured
PostgreSQL database. It does not create another broker, cache, database, or
MinIO server.

## Repository audit and implementation plan

- **Reused:** root Compose RabbitMQ (`rabbitmq`) and Valkey (`valkey`), root
  `DATABASE_URL` (documented as Neon), Python 3.14, Poetry, pytest, and the
  backend's existing item/API contracts. The backend uses `asyncpg`; the
  separate chat service uses SQLAlchemy/Alembic.
- **Existing operations conventions:** configuration is supplied from root
  `.env`/`.env.example`; backend logs to console and rotating files; tests use
  pytest. No tracked GitHub Actions workflow files were found.
- **Added:** a Tripoli listing parser, validated task/offer contracts, a
  durable RabbitMQ scheduler/worker path, Redis lock, MinIO Bronze/Silver
  storage, PostgreSQL job/task/manifests, and a standalone SQL migration.
- **Integration boundary:** normalized offers are staged only. The existing
  `/api/v1/items/batch` route requires an authorized business API token and
  creates marketplace items. The user-facing `/items/import` endpoint is
  currently a placeholder, not a reusable import service. This pipeline does
  not call either route or publish offers; that requires an explicit product
  decision and authorization.
- **Infrastructure changes:** two optional Compose-profile services use the
  shared infrastructure. No MinIO service is added. The repository has an
  Apache MinIO proxy config for port 9001 but no MinIO deployment, S3 API
  endpoint, credentials, or bucket policy. Configure the internal MinIO S3 API
  endpoint and a least-privilege service account before starting the worker.
- **Unresolved source policy:** Tripoli.land's public `robots.txt` allows
  general crawling but marks `use=reference`
  ([robots.txt](https://tripoli.land/robots.txt)); its other terms are not
  included in this repository. Therefore live collection is disabled by
  default. Check applicable terms and permissions before enabling it,
  especially before republication or marketplace import.

## Local setup

1. Configure the root `.env` as for the main application. Add:

   ```dotenv
   MINIO_ENDPOINT=minio.internal:9000
   MINIO_ACCESS_KEY=...
   MINIO_SECRET_KEY=...
   MINIO_BUCKET=graintrade-data
   MINIO_SECURE=false
   TRIPOLI_ENABLED=false
   TRIPOLI_INTERVAL_MINUTES=60
   ```

   `MINIO_ENDPOINT` is host:port for the S3 API, not the Apache console proxy.
   The configured user must be able to check/create the bucket and write
   objects. Bucket creation is limited to the configured bucket.

2. Apply the metadata migration once to the same PostgreSQL database used by
   the application:

   ```bash
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f data-pipeline/migrations/001_pipeline_metadata.sql
   ```

3. After confirming source permissions, opt in and start the pipeline:

   ```bash
   # Set TRIPOLI_ENABLED=true in the root .env first.
   docker compose --profile data-pipeline up --build -d
   ```

   The `data-pipeline-scheduler` publishes a task immediately and then at the
   configured interval; `data-pipeline-marketplace-worker` consumes it. To
   start just the pipeline and its in-Compose dependencies, name the services:

   ```bash
   docker compose --profile data-pipeline up --build -d \
     rabbitmq valkey data-pipeline-scheduler data-pipeline-marketplace-worker
   ```

   To enqueue a one-off task:

   ```bash
   docker compose run --rm data-pipeline-scheduler \
     python -m data_pipeline.main trigger-tripoli
   ```

   Both Compose services are profile-gated and do not start with the regular
   application stack.

## Data and reliability

- Raw JSON snapshots are written under `bronze/marketplace/source=tripoli_land`
  and normalized Parquet under `silver/marketplace_offers`, partitioned by
  extraction date and a unique ingestion ID.
- A new object path is generated for every extraction; previous snapshots are
  not overwritten. PostgreSQL records the job, task, and Bronze/Silver object
  manifests.
- RabbitMQ messages are persistent and publisher-confirmed. Worker
  acknowledgements are manual; failed tasks use exponentially delayed retries
  and then a durable dead-letter queue. Duplicate completed task IDs are
  ignored. Redis locks use an expiry and token-checked release.
- The parser requests the public listing only after checking `robots.txt`,
  uses a configurable timeout and identifiable user agent, and does not
  bypass access controls. The default schedule is hourly.
- Grain-price, FX, futures, Gold analytics, and the marketplace application
  adapter are not implemented in this initial vertical slice. Other logical
  queues are declared for later milestones.

## Tests

```bash
cd data-pipeline
poetry install
poetry run pytest
```
