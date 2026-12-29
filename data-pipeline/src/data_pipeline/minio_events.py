import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import unquote_plus
from uuid import UUID

import aio_pika

from data_pipeline.config import Settings
from data_pipeline.contracts import TripoliOffer
from data_pipeline.messaging.rabbitmq import PipelineRabbitMQ, exponential_retry_delay
from data_pipeline.messaging.topology import MINIO_EVENT_QUEUES
from data_pipeline.storage.object_store import ObjectStore
from data_pipeline.storage.repository import PipelineRepository
from data_pipeline.transform import parquet_bytes

logger = logging.getLogger("data_pipeline.minio_events")

TRIPOLI_BRONZE_PREFIX = "bronze/marketplace/source=tripoli_land/"
SUPPORTED_OBJECT_CREATED_EVENTS = {
    "s3:ObjectCreated:Put",
    "s3:ObjectCreated:Post",
    "s3:ObjectCreated:Copy",
    "s3:ObjectCreated:CompleteMultipartUpload",
}


@dataclass(frozen=True)
class MinioObjectEvent:
    bucket: str
    object_key: str
    event_name: str
    etag: str
    version_id: str | None


def parse_minio_notification(payload: bytes) -> list[MinioObjectEvent]:
    try:
        notification = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("MinIO notification is not valid JSON.") from error
    if not isinstance(notification, dict) or not isinstance(
        notification.get("Records"), list
    ):
        raise ValueError("MinIO notification must contain a Records array.")

    events = []
    for record in notification["Records"]:
        try:
            s3 = record["s3"]
            bucket = s3["bucket"]["name"]
            object_info = s3["object"]
            encoded_key = object_info["key"]
            event_name = record["eventName"]
        except (KeyError, TypeError) as error:
            raise ValueError("MinIO notification record is missing S3 fields.") from error
        if not all(isinstance(value, str) and value for value in (bucket, encoded_key)):
            raise ValueError("MinIO notification bucket and object key are required.")
        if (
            not isinstance(event_name, str)
            or event_name not in SUPPORTED_OBJECT_CREATED_EVENTS
        ):
            raise ValueError(f"Unsupported MinIO event type: {event_name!r}")
        etag = object_info.get("eTag", "")
        version_id = object_info.get("versionId")
        if not isinstance(etag, str) or (
            version_id is not None and not isinstance(version_id, str)
        ):
            raise ValueError("MinIO notification ETag or version ID is invalid.")
        events.append(
            MinioObjectEvent(
                bucket=bucket,
                object_key=unquote_plus(encoded_key),
                event_name=event_name,
                etag=etag.strip('"'),
                version_id=version_id or None,
            )
        )
    if not events:
        raise ValueError("MinIO notification contains no object events.")
    return events


def resolve_dataset(event: MinioObjectEvent) -> tuple[str, str]:
    if event.object_key.startswith(TRIPOLI_BRONZE_PREFIX):
        return "marketplace_offers", "tripoli.land"
    raise ValueError(f"Unsupported Bronze dataset object: {event.object_key}")


def _silver_path(ingestion_id: UUID, extracted_at: datetime) -> str:
    partition = (
        f"year={extracted_at:%Y}/month={extracted_at:%m}/day={extracted_at:%d}"
    )
    return f"silver/marketplace_offers/{partition}/{ingestion_id}.parquet"


class MinioObjectProcessor:
    def __init__(
        self,
        settings: Settings,
        repository: PipelineRepository,
        object_store: ObjectStore,
    ):
        self.settings = settings
        self.repository = repository
        self.object_store = object_store

    async def process(self, event: MinioObjectEvent) -> bool:
        if event.bucket != self.settings.minio_bucket:
            raise ValueError(f"Unexpected MinIO bucket: {event.bucket}")
        if not event.object_key.startswith("bronze/"):
            raise ValueError("Only Bronze object events can be processed.")
        dataset, source = resolve_dataset(event)
        claim_token = await self.repository.claim_object(
            event.bucket,
            event.object_key,
            event.version_id,
            event.etag,
            dataset,
            source,
            self.settings.minio_processing_lease_seconds,
        )
        if claim_token is None:
            logger.info(
                "Skipping duplicate or currently leased Bronze object",
                extra={"object_key": event.object_key},
            )
            return False

        try:
            snapshot = json.loads(
                await self.object_store.get_bytes(event.object_key, event.version_id)
            )
            if not isinstance(snapshot, dict):
                raise ValueError("Bronze snapshot must be a JSON object.")
            if snapshot.get("schema_version") != 1 or snapshot.get("source") != source:
                raise ValueError("Unsupported Bronze snapshot schema or source.")
            ingestion_id = UUID(snapshot["ingestion_id"])
            extracted_at = datetime.fromisoformat(snapshot["extracted_at"])
            if extracted_at.tzinfo is None or extracted_at.utcoffset() is None:
                raise ValueError("Bronze snapshot extracted_at must include a timezone.")
            records = snapshot.get("records")
            if not isinstance(records, list):
                raise ValueError("Bronze snapshot records must be an array.")
            offers = [TripoliOffer.model_validate(record) for record in records]
            unique_offers = {
                offer.external_id: offer for offer in offers
            }
            normalized_offers = list(unique_offers.values())
            silver_path = _silver_path(ingestion_id, extracted_at)
            await self.object_store.put_bytes(
                silver_path,
                parquet_bytes(normalized_offers),
                "application/vnd.apache.parquet",
            )
            await self.repository.complete_object(
                claim_token,
                event.bucket,
                event.object_key,
                event.version_id,
                event.etag,
                dataset,
                source,
                ingestion_id,
                silver_path,
                len(normalized_offers),
                extracted_at,
            )
            logger.info(
                "Bronze object transformed and manifested",
                extra={
                    "object_key": event.object_key,
                    "silver_path": silver_path,
                    "record_count": len(normalized_offers),
                },
            )
            return True
        except Exception as error:
            await self.repository.fail_object(
                claim_token, f"{type(error).__name__}: {error}"
            )
            raise

    async def reconcile(self) -> int:
        repaired = 0
        async for object_info in self.object_store.list_objects("bronze/"):
            if (
                object_info.is_dir
                or object_info.is_delete_marker
                or not object_info.object_name
            ):
                continue
            event = MinioObjectEvent(
                bucket=self.settings.minio_bucket,
                object_key=object_info.object_name,
                event_name="s3:ObjectCreated:Put",
                etag=object_info.etag or "",
                version_id=object_info.version_id,
            )
            try:
                dataset, source = resolve_dataset(event)
            except ValueError:
                continue
            if not await self.repository.reconciliation_candidate(
                event.bucket,
                event.object_key,
                event.version_id,
                event.etag,
                self.settings.minio_processing_lease_seconds,
            ):
                continue
            try:
                repaired += await self.process(event)
            except Exception:
                logger.exception(
                    "Bronze reconciliation failed",
                    extra={
                        "object_key": event.object_key,
                        "dataset": dataset,
                        "source": source,
                    },
                )
        return repaired


class MinioEventConsumer:
    def __init__(
        self,
        settings: Settings,
        rabbitmq: PipelineRabbitMQ,
        processor: MinioObjectProcessor,
    ):
        self.settings = settings
        self.rabbitmq = rabbitmq
        self.processor = processor

    async def on_message(
        self, message: aio_pika.IncomingMessage, queue_name: str
    ) -> None:
        try:
            events = parse_minio_notification(message.body)
        except ValueError:
            logger.exception("Invalid or unsupported MinIO notification")
            await message.reject(requeue=False)
            return

        try:
            for event in events:
                if event.bucket != self.settings.minio_bucket:
                    raise ValueError(f"Unexpected MinIO bucket: {event.bucket}")
                if not event.object_key.startswith("bronze/"):
                    raise ValueError("Only Bronze object events can be processed.")
                resolve_dataset(event)
        except ValueError:
            logger.exception("Unsupported MinIO object notification")
            await message.reject(requeue=False)
            return

        headers = dict(message.headers or {})
        try:
            retry_count = int(headers.get("x-retry-count", 0))
            if retry_count < 0:
                raise ValueError("x-retry-count cannot be negative")
        except (TypeError, ValueError):
            logger.exception("Invalid MinIO notification retry header")
            await message.reject(requeue=False)
            return

        try:
            for event in events:
                await self.processor.process(event)
        except Exception as error:
            logger.exception(
                "MinIO event processing failed",
                extra={"queue": queue_name},
            )
            headers["x-retry-count"] = retry_count + 1
            try:
                if retry_count < self.settings.max_retries:
                    delay = exponential_retry_delay(
                        self.settings.retry_base_delay_seconds,
                        self.settings.retry_max_delay_seconds,
                        retry_count,
                    )
                    await self.rabbitmq.publish_retry(
                        queue_name, message.body, headers, delay
                    )
                else:
                    await self.rabbitmq.publish_dead_letter(
                        queue_name, message.body, headers
                    )
                await message.ack()
            except Exception:
                logger.exception(
                    "Could not transfer MinIO notification to retry/dead-letter queue",
                    extra={"queue": queue_name, "error": str(error)},
                )
                await message.nack(requeue=True)
            return
        await message.ack()

async def reconciliation_loop(
    processor: MinioObjectProcessor, interval_seconds: int
) -> None:
    while True:
        try:
            repaired = await processor.reconcile()
            if repaired:
                logger.warning(
                    "Bronze-to-manifest reconciliation recovered objects",
                    extra={"record_count": repaired},
                )
        except Exception:
            logger.exception("Bronze-to-manifest reconciliation pass failed")
        await asyncio.sleep(interval_seconds)
