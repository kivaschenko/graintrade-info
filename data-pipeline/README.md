# GrainTrade.info data pipeline

An opt-in Python service for asynchronous collection and staged storage. It
shares the root Compose RabbitMQ and Valkey services and the configured
PostgreSQL database. MinIO publishes Bronze object-created notifications
directly to RabbitMQ; Python ingestion workers do not publish follow-up events
or write Silver outputs.

## Repository audit and implementation plan

- **Reused:** root Compose RabbitMQ (`rabbitmq`) and Valkey (`valkey`), root
  `DATABASE_URL` (documented as Neon), Python 3.14, Poetry, pytest, and the
  backend's existing item/API contracts. The backend uses `asyncpg`; the
  separate chat service uses SQLAlchemy/Alembic.
- **Existing operations conventions:** configuration is supplied from root
  `.env`/`.env.example`; backend logs to console and rotating files; tests use
  pytest. No tracked GitHub Actions workflow files were found.
- **Added:** a Tripoli listing parser, validated task/offer contracts, a
  durable RabbitMQ scheduler/worker path, Redis lock, MinIO Bronze storage,
  native MinIO-to-RabbitMQ events, a Silver event consumer, PostgreSQL
  processing manifests, reconciliation, and standalone SQL migrations.
- **Integration boundary:** normalized offers are staged only. The existing
  `/api/v1/items/batch` route requires an authorized business API token and
  creates marketplace items. The user-facing `/items/import` endpoint is
  currently a placeholder, not a reusable import service. This pipeline does
  not call either route or publish offers; that requires an explicit product
  decision and authorization.
- **Infrastructure changes:** optional Compose-profile services use the
  shared infrastructure. No MinIO service is added. The repository has an
  Apache MinIO proxy config for port 9001 but no MinIO deployment, S3 API
  endpoint, credentials, server edition/version, or bucket policy. Verify the
  exact deployed MinIO build and its AMQP support before enabling the
  notification configuration below.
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
   MINIO_RECONCILE_INTERVAL_SECONDS=300
   MINIO_PROCESSING_LEASE_SECONDS=900
   TRIPOLI_ENABLED=false
   TRIPOLI_INTERVAL_MINUTES=60
   ```

   `MINIO_ENDPOINT` is host:port for the S3 API, not the Apache console proxy.
   The configured user must be able to check/create the bucket, write objects,
   list Bronze objects for reconciliation, and read referenced Bronze objects.

2. Apply the metadata migration once to the same PostgreSQL database used by
   the application:

   ```bash
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 \
     -f data-pipeline/migrations/001_pipeline_metadata.sql
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 \
     -f data-pipeline/migrations/002_minio_event_processing.sql
   ```

3. After confirming source permissions, opt in and start the pipeline:

   ```bash
   # Set TRIPOLI_ENABLED=true in the root .env first.
   docker compose --profile data-pipeline up --build -d \
     data-pipeline-scheduler data-pipeline-marketplace-worker \
     data-pipeline-minio-event-worker
   ```

   The `data-pipeline-scheduler` publishes collection tasks;
   `data-pipeline-marketplace-worker` writes raw snapshots to Bronze; and
   `data-pipeline-minio-event-worker` consumes native notifications, writes
   Silver Parquet, and runs periodic reconciliation. To start just these
   services and their in-Compose dependencies, name the services:

   ```bash
   docker compose --profile data-pipeline up --build -d \
     rabbitmq valkey data-pipeline-scheduler data-pipeline-marketplace-worker \
     data-pipeline-minio-event-worker
   ```

   To enqueue a one-off task:

   ```bash
   docker compose run --rm data-pipeline-scheduler \
     python -m data_pipeline.main trigger-tripoli
   ```

   All pipeline Compose services are profile-gated and do not start with the regular
   application stack.

## MinIO AMQP notification topology

The repository does not pin or deploy a MinIO server, so its exact version and
edition cannot be verified here. Before changing server configuration, inspect
the deployed build (`mc admin info minio`, plus the server image tag/digest or
vendor package metadata) and confirm that this exact build supports AMQP
notification targets and persistent notification queues. Do not silently
substitute a different edition or assume support from the `mc` client version.
If the deployed server does not support the AMQP target options below, stop and
select a supported MinIO release before enabling event processing.
See the current [MinIO AIStor AMQP notification
reference](https://docs.min.io/aistor/reference/aistor-server/settings/notifications/amqp/)
and [RabbitMQ setup
guide](https://docs.min.io/aistor/administration/bucket-notifications/publish-events-to-amqp/),
then verify behavior against the exact deployed server release.

The worker declares durable topic exchange `minio.events`, queues
`bronze.market.events` and `bronze.marketplace.events`, and binds them to
`market.#` and `marketplace.#`. For the implemented Tripoli dataset, configure
one AMQP target with routing key `marketplace.tripoli` and subscribe only to
the Bronze Tripoli JSON prefix. Configure a separate target/routing key for
each future market dataset. Do not subscribe `silver/` or `gold/` prefixes.
MinIO sends only event metadata; the worker downloads the Bronze object from
the S3 API.

1. Ensure MinIO can reach the existing RabbitMQ host and port using the
   existing `RABBITMQ_USER` and `RABBITMQ_PASS`. `MINIO_AMQP_URL` must be an
   AMQP URI with URL-encoded credentials and the correct vhost; store it in a
   protected shell/secret manager, not in source control. The exchange is
   `minio.events` and its type is `topic`.
2. Confirm the exact target options exist with the installed server build, then
   configure the target. Set `queue_dir` to a server-writable directory on
   persistent storage and keep a finite `queue_limit`:

   ```bash
   mc admin info minio
   mc admin config get minio notify_amqp
   mc admin config set minio notify_amqp:marketplace \
     enable=on url="$MINIO_AMQP_URL" exchange=minio.events \
     exchange_type=topic routing_key=marketplace.tripoli delivery_mode=2 \
     durable=on mandatory=on publisher_confirms=on internal=off auto_deleted=off \
     queue_dir=/data/minio-amqp/marketplace queue_limit=100000
   mc admin config get minio notify_amqp:marketplace
   ```

   The `mc admin config set` command is also a support check: if the server
   rejects the AMQP target or any required option, do not proceed. The
   persistent queue directory must survive MinIO restarts. Runtime
   `mc admin config set` changes apply immediately; if the target is configured
   through environment variables instead, update every server node and restart
   the deployment.
3. Add only the `put`-class object-created event subscription for the Bronze
   Tripoli prefix, then inspect it. MinIO's `put` selector covers `Put`, `Post`,
   `Copy`, and `CompleteMultipartUpload`; the consumer accepts those
   `ObjectCreated` names and dead-letters unsupported event types:

   ```bash
   mc event add minio/"$MINIO_BUCKET" arn:minio:sqs::marketplace:amqp \
     --event put --prefix bronze/marketplace/source=tripoli_land/
   mc event list minio/"$MINIO_BUCKET"
   mc event target list minio
   ```

   The prefix filter prevents Silver and Gold outputs from feeding back into
   the Bronze workflow. If a future source uses a different Bronze prefix,
   create a separate target with its own fixed routing key and prefix filter.
4. To remove the subscription, then disable/remove its target configuration:

   ```bash
   mc event remove minio/"$MINIO_BUCKET" \
     arn:minio:sqs::marketplace:amqp
   mc event list minio/"$MINIO_BUCKET"
   mc admin config set minio notify_amqp:marketplace enable=off
   ```

   `mc admin config get minio notify_amqp:marketplace`,
   `mc event target list minio`, and `mc admin info minio` are the inspection
   commands. If environment variables set the target, remove/update them on
   every MinIO node and restart the deployment. Keep target credentials aligned
   with the existing RabbitMQ credentials; do not add a separate broker or
   publish notifications from the Python ingestion worker.

## Data and reliability

- Raw JSON snapshots are written under `bronze/marketplace/source=tripoli_land`.
  MinIO notifications route these objects to the marketplace queue, where the
  event consumer validates, normalizes, deduplicates by `external_id`, and
  writes deterministic Parquet paths under `silver/marketplace_offers`.
- A new Bronze object path is generated for every extraction. PostgreSQL stores
  per-object event state, attempts, ETag/version identity, errors, and the
  resulting Bronze/Silver manifests. Repeated notifications are idempotent;
  stale claims can be reclaimed after the processing lease expires.
- RabbitMQ messages are persistent and publisher-confirmed. Worker
  acknowledgements are manual and happen only after the Silver object and
  PostgreSQL manifests are persisted. Failures use delayed retries and durable
  dead-letter queues. MinIO's AMQP queue directory must be persistent on the
  server. Reconciliation scans Bronze against PostgreSQL every configured
  interval to recover missed notifications and expired processing claims; this
  is a recovery check, not the normal ingestion/polling path.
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

For a manual recovery scan after deployment:

```bash
docker compose --profile data-pipeline run --rm \
  data-pipeline-minio-event-worker \
  python -m data_pipeline.main minio-reconcile
```

The automated tests exercise notification parsing, object download,
deduplication, Parquet output, manifest-before-ack ordering, duplicate delivery,
and recovery of an interrupted claim. To run the opt-in live integration test,
apply both migrations, configure the verified MinIO AMQP target and prefix
subscription above, set the normal `.env` service credentials, then run:

```bash
cd data-pipeline
MINIO_EVENT_INTEGRATION=true poetry run pytest tests/test_minio_event_integration.py
```

It uploads test-only objects to the configured bucket and removes those exact
objects/manifests afterward. No MinIO server is included in this repository.
