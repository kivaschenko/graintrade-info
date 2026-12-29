import asyncio
import json
import logging
import signal
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4

import aio_pika
import redis.asyncio as redis
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from data_pipeline.config import Settings
from data_pipeline.contracts import PipelineTask
from data_pipeline.ingestion.tripoli import TripoliParser, parse_tripoli_listing
from data_pipeline.minio_events import (
    MinioEventConsumer,
    MinioObjectProcessor,
    reconciliation_loop,
)
from data_pipeline.messaging.rabbitmq import PipelineRabbitMQ, exponential_retry_delay
from data_pipeline.messaging.topology import MINIO_EVENT_QUEUES
from data_pipeline.storage.object_store import ObjectStore
from data_pipeline.storage.repository import PipelineRepository

logger = logging.getLogger("data_pipeline")
TRIPOLI_QUEUE = "marketplace.tripoli.collect"


def _json_log_record(record: logging.LogRecord) -> str:
    payload = {
        "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
        "level": record.levelname,
        "logger": record.name,
        "message": record.getMessage(),
    }
    for key in ("task_id", "source", "record_count", "duration_ms"):
        if hasattr(record, key):
            payload[key] = getattr(record, key)
    if record.exc_info:
        payload["exception"] = logging.Formatter().formatException(record.exc_info)
    return json.dumps(payload, ensure_ascii=False)


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return _json_log_record(record)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(_JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


def _bronze_path(ingestion_id: UUID, extracted_at: datetime) -> str:
    partition = (
        f"year={extracted_at:%Y}/month={extracted_at:%m}/day={extracted_at:%d}"
    )
    stem = f"marketplace/source=tripoli_land/{partition}/{ingestion_id}"
    return f"bronze/{stem}.json"


class TripoliWorker:
    def __init__(
        self,
        settings: Settings,
        repository: PipelineRepository,
        object_store: ObjectStore,
        rabbitmq: PipelineRabbitMQ,
        redis_client: redis.Redis,
    ):
        self.settings = settings
        self.repository = repository
        self.object_store = object_store
        self.rabbitmq = rabbitmq
        self.redis = redis_client

    async def process(self, task: PipelineTask) -> None:
        if not await self.repository.claim_task(task):
            logger.info("Skipping completed duplicate", extra={"task_id": str(task.task_id)})
            return

        started = time.monotonic()
        lock_key = "data-pipeline:lock:tripoli-land"
        lock_token = str(uuid4())
        acquired = await self.redis.set(lock_key, lock_token, nx=True, ex=1800)
        if not acquired:
            raise RuntimeError("Another Tripoli.land collection is already running.")

        parser = TripoliParser(
            self.settings.tripoli_base_url,
            self.settings.http_timeout_seconds,
            self.settings.http_user_agent,
        )
        try:
            html, final_url, extracted_at = await parser.fetch()
            offers = parse_tripoli_listing(html, final_url, extracted_at)
            ingestion_id = uuid4()
            bronze_path = _bronze_path(ingestion_id, extracted_at)
            raw_snapshot = {
                "schema_version": 1,
                "ingestion_id": str(ingestion_id),
                "source": "tripoli.land",
                "request_url": final_url,
                "extracted_at": extracted_at.isoformat(),
                "response_body": html,
                "records": [offer.model_dump(mode="json") for offer in offers],
            }
            await self.object_store.put_bytes(
                bronze_path,
                json.dumps(raw_snapshot, ensure_ascii=False).encode(),
                "application/json",
            )
            await self.repository.complete_task(
                task.task_id,
                "marketplace_offers",
                "tripoli.land",
                ingestion_id,
                bronze_path,
                len(offers),
                extracted_at,
            )
            logger.info(
                "Tripoli.land snapshot stored",
                extra={
                    "task_id": str(task.task_id),
                    "source": "tripoli.land",
                    "record_count": len(offers),
                    "duration_ms": round((time.monotonic() - started) * 1000),
                },
            )
        finally:
            await parser.close()
            await self.redis.eval(
                "if redis.call('get', KEYS[1]) == ARGV[1] "
                "then return redis.call('del', KEYS[1]) else return 0 end",
                1,
                lock_key,
                lock_token,
            )

    async def on_message(self, message: aio_pika.IncomingMessage) -> None:
        headers = dict(message.headers or {})
        retry_count = int(headers.get("x-retry-count", 0))
        try:
            task = PipelineTask.model_validate_json(message.body)
            if task.task_type != TRIPOLI_QUEUE:
                raise ValueError(f"Unsupported task type: {task.task_type}")
        except Exception:
            logger.exception("Invalid pipeline message; rejecting to dead-letter queue")
            await message.reject(requeue=False)
            return

        try:
            self.settings.require_tripoli_enabled()
            await self.process(task)
        except Exception as error:
            logger.exception(
                "Pipeline task failed",
                extra={"task_id": str(task.task_id), "source": task.source},
            )
            next_retry = retry_count + 1
            try:
                await self.repository.fail_task(
                    task.task_id, next_retry, f"{type(error).__name__}: {error}"
                )
            except Exception:
                logger.exception(
                    "Could not persist task failure",
                    extra={"task_id": str(task.task_id)},
                )
            try:
                headers["x-retry-count"] = next_retry
                if retry_count < self.settings.max_retries:
                    delay = exponential_retry_delay(
                        self.settings.retry_base_delay_seconds,
                        self.settings.retry_max_delay_seconds,
                        retry_count,
                    )
                    await self.rabbitmq.publish_retry(
                        TRIPOLI_QUEUE, message.body, headers, delay
                    )
                else:
                    await self.repository.dead_letter_task(
                        task.task_id, next_retry, f"{type(error).__name__}: {error}"
                    )
                    await self.rabbitmq.publish_dead_letter(
                        TRIPOLI_QUEUE, message.body, headers
                    )
                await message.ack()
            except Exception:
                logger.exception(
                    "Failed to transfer task to retry/dead-letter queue",
                    extra={"task_id": str(task.task_id)},
                )
                await message.nack(requeue=True)
            return
        await message.ack()


async def _open_runtime(settings: Settings):
    repository = await PipelineRepository.connect(settings.database_url)
    object_store = ObjectStore(settings)
    await object_store.ensure_bucket()
    redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    await redis_client.ping()
    rabbitmq = PipelineRabbitMQ(settings)
    await rabbitmq.connect()
    return repository, object_store, redis_client, rabbitmq


async def run_worker(settings: Settings) -> None:
    if not settings.tripoli_enabled:
        logger.info("Marketplace worker idle; Tripoli.land collection is disabled")
        await _wait_for_shutdown()
        return
    settings.require_storage()
    repository, object_store, redis_client, rabbitmq = await _open_runtime(settings)
    worker = TripoliWorker(settings, repository, object_store, rabbitmq, redis_client)
    queue = await rabbitmq.channel.get_queue(TRIPOLI_QUEUE)
    await queue.consume(worker.on_message, no_ack=False)
    logger.info("Marketplace worker ready", extra={"source": "tripoli.land"})
    try:
        await _wait_for_shutdown()
    finally:
        await rabbitmq.close()
        await redis_client.aclose()
        await repository.close()


async def run_minio_event_worker(settings: Settings) -> None:
    settings.require_storage()
    repository = await PipelineRepository.connect(settings.database_url)
    object_store = ObjectStore(settings)
    rabbitmq = PipelineRabbitMQ(settings)
    reconcile_task = None
    try:
        await object_store.ensure_bucket()
        await rabbitmq.connect()
        processor = MinioObjectProcessor(settings, repository, object_store)
        consumer = MinioEventConsumer(settings, rabbitmq, processor)
        reconcile_task = asyncio.create_task(
            reconciliation_loop(processor, settings.minio_reconcile_interval_seconds)
        )
        if rabbitmq.channel is None:
            raise RuntimeError("RabbitMQ connection is not established.")
        for queue_name in MINIO_EVENT_QUEUES:
            queue = await rabbitmq.channel.get_queue(queue_name)
            await queue.consume(
                lambda message, name=queue_name: consumer.on_message(message, name),
                no_ack=False,
            )
        logger.info("MinIO event consumer ready")
        await _wait_for_shutdown()
    finally:
        if reconcile_task is not None:
            reconcile_task.cancel()
            await asyncio.gather(reconcile_task, return_exceptions=True)
        await rabbitmq.close()
        await repository.close()


async def run_minio_reconciliation(settings: Settings) -> int:
    settings.require_storage()
    repository = await PipelineRepository.connect(settings.database_url)
    object_store = ObjectStore(settings)
    try:
        await object_store.ensure_bucket()
        processor = MinioObjectProcessor(settings, repository, object_store)
        return await processor.reconcile()
    finally:
        await repository.close()


async def run_scheduler(settings: Settings) -> None:
    if not settings.tripoli_enabled:
        logger.info("Pipeline scheduler idle; Tripoli.land collection is disabled")
        await _wait_for_shutdown()
        return
    rabbitmq = PipelineRabbitMQ(settings)
    await rabbitmq.connect()

    async def enqueue_tripoli() -> None:
        task = PipelineTask(
            task_type=TRIPOLI_QUEUE,
            source="tripoli.land",
            scheduled_at=datetime.now(timezone.utc),
        )
        await rabbitmq.publish(TRIPOLI_QUEUE, task.model_dump(mode="json"))
        logger.info("Scheduled Tripoli.land collection", extra={"task_id": str(task.task_id)})

    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        enqueue_tripoli,
        "interval",
        minutes=settings.tripoli_interval_minutes,
        id="tripoli-land-collection",
        replace_existing=True,
        next_run_time=datetime.now(timezone.utc),
    )
    scheduler.start()
    logger.info(
        "Pipeline scheduler ready",
        extra={"source": "tripoli.land"},
    )
    try:
        await _wait_for_shutdown()
    finally:
        scheduler.shutdown(wait=False)
        await rabbitmq.close()


async def trigger_tripoli(settings: Settings) -> None:
    settings.require_tripoli_enabled()
    rabbitmq = PipelineRabbitMQ(settings)
    await rabbitmq.connect()
    try:
        task = PipelineTask(
            task_type=TRIPOLI_QUEUE,
            source="tripoli.land",
            scheduled_at=datetime.now(timezone.utc),
        )
        await rabbitmq.publish(TRIPOLI_QUEUE, task.model_dump(mode="json"))
        logger.info("Tripoli.land task published", extra={"task_id": str(task.task_id)})
    finally:
        await rabbitmq.close()


async def _wait_for_shutdown() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await stop.wait()
