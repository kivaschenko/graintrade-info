import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import aio_pika
import polars as pl
import pytest

from data_pipeline.config import Settings
from data_pipeline.messaging.rabbitmq import PipelineRabbitMQ
from data_pipeline.minio_events import MinioEventConsumer, MinioObjectProcessor
from data_pipeline.storage.object_store import ObjectStore
from data_pipeline.storage.repository import PipelineRepository

pytestmark = pytest.mark.skipif(
    os.getenv("MINIO_EVENT_INTEGRATION") != "true",
    reason="Set MINIO_EVENT_INTEGRATION=true to use configured MinIO, RabbitMQ, and PostgreSQL.",
)


def _snapshot(ingestion_id, extracted_at) -> bytes:
    return json.dumps(
        {
            "schema_version": 1,
            "ingestion_id": str(ingestion_id),
            "source": "tripoli.land",
            "request_url": "https://tripoli.land/",
            "extracted_at": extracted_at.isoformat(),
            "response_body": "<html/>",
            "records": [
                {
                    "external_id": f"integration-{ingestion_id}",
                    "source_url": "https://tripoli.land/integration-test",
                    "title": "Integration test wheat",
                    "seller": "Test seller",
                    "location": "Test region",
                    "quantity_text": "100",
                    "price_amount": "20",
                    "price_currency": "USD",
                    "published_at_text": None,
                    "extracted_at": extracted_at.isoformat(),
                }
            ],
        }
    ).encode()


@pytest.mark.asyncio
async def test_native_minio_notification_delivery_duplicate_and_worker_recovery():
    settings = Settings(_env_file=Path(__file__).resolve().parents[2] / ".env")
    settings.require_storage()
    repository = await PipelineRepository.connect(settings.database_url)
    object_store = ObjectStore(settings)
    rabbitmq = PipelineRabbitMQ(settings)
    object_keys = []
    silver_paths = []
    ingestion_ids = []
    queue = None
    consumer_tag = None
    delivery_event = asyncio.Event()
    delivered_bodies = []
    try:
        await object_store.ensure_bucket()
        await rabbitmq.connect()
        if rabbitmq.channel is None or rabbitmq.minio_event_exchange is None:
            raise RuntimeError("RabbitMQ event topology was not initialized.")
        queue = await rabbitmq.channel.get_queue("bronze.marketplace.events")
        processor = MinioObjectProcessor(settings, repository, object_store)
        consumer = MinioEventConsumer(settings, rabbitmq, processor)

        async def consume(message):
            delivered_bodies.append(message.body)
            await consumer.on_message(message, "bronze.marketplace.events")
            delivery_event.set()

        consumer_tag = await queue.consume(consume, no_ack=False)

        async def wait_for_delivery(count):
            while len(delivered_bodies) < count:
                delivery_event.clear()
                if len(delivered_bodies) >= count:
                    break
                await asyncio.wait_for(delivery_event.wait(), timeout=60)

        async def wait_for_manifest(ingestion_id):
            async with repository.pool.acquire() as connection:
                for _ in range(120):
                    manifest_count = await connection.fetchval(
                        """
                        SELECT COUNT(*) FROM ingestion_manifests
                        WHERE ingestion_id = $1 AND layer IN ('bronze', 'silver')
                        """,
                        ingestion_id,
                    )
                    if manifest_count == 2:
                        return await connection.fetchval(
                            """
                            SELECT object_path FROM ingestion_manifests
                            WHERE ingestion_id = $1 AND layer = 'silver'
                            """,
                            ingestion_id,
                        )
                    await asyncio.sleep(0.5)
            raise TimeoutError(f"Manifests were not completed for {ingestion_id}.")

        async def upload_bronze():
            ingestion_id = uuid4()
            extracted_at = datetime.now(timezone.utc)
            object_key = (
                "bronze/marketplace/source=tripoli_land/"
                f"year={extracted_at:%Y}/month={extracted_at:%m}/"
                f"day={extracted_at:%d}/{ingestion_id}.json"
            )
            await object_store.put_bytes(
                object_key, _snapshot(ingestion_id, extracted_at), "application/json"
            )
            object_info = await asyncio.to_thread(
                object_store.client.stat_object,
                settings.minio_bucket,
                object_key,
            )
            return ingestion_id, object_key, object_info

        first_id, first_key, first_info = await upload_bronze()
        ingestion_ids.append(first_id)
        object_keys.append((first_key, first_info.version_id))
        await wait_for_delivery(1)
        silver_path = await wait_for_manifest(first_id)
        assert silver_path is not None
        silver_paths.append(silver_path)
        parquet = await object_store.get_bytes(silver_path)
        assert pl.read_parquet(parquet).height == 1

        await rabbitmq.minio_event_exchange.publish(
            aio_pika.Message(
                body=delivered_bodies[0],
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            ),
            routing_key="marketplace.tripoli",
            mandatory=True,
        )
        await wait_for_delivery(2)
        async with repository.pool.acquire() as connection:
            first_attempt_count = await connection.fetchval(
                """
                SELECT attempt_count FROM object_processing
                WHERE bucket = $1 AND object_key = $2
                  AND version_id = COALESCE($3, '') AND etag = $4
                """,
                settings.minio_bucket,
                first_key,
                first_info.version_id,
                first_info.etag.strip('"'),
            )
        assert first_attempt_count == 1

        await queue.cancel(consumer_tag)
        consumer_tag = None
        second_id, second_key, second_info = await upload_bronze()
        ingestion_ids.append(second_id)
        object_keys.append((second_key, second_info.version_id))
        claim_token = await repository.claim_object(
            settings.minio_bucket,
            second_key,
            second_info.version_id,
            second_info.etag.strip('"'),
            "marketplace_offers",
            "tripoli.land",
            settings.minio_processing_lease_seconds,
        )
        assert claim_token is not None
        async with repository.pool.acquire() as connection:
            await connection.execute(
                """
                UPDATE object_processing
                SET processing_started_at = NOW() - INTERVAL '1 hour',
                    updated_at = NOW() - INTERVAL '1 hour'
                WHERE claim_token = $1
                """,
                claim_token,
            )

        consumer_tag = await queue.consume(consume, no_ack=False)
        await wait_for_delivery(3)
        second_silver_path = await wait_for_manifest(second_id)
        assert second_silver_path is not None
        silver_paths.append(second_silver_path)
        assert (await object_store.get_bytes(second_silver_path))
    finally:
        if queue is not None and consumer_tag is not None:
            await queue.cancel(consumer_tag)
        for object_key, version_id in object_keys:
            await asyncio.to_thread(
                object_store.client.remove_object,
                settings.minio_bucket,
                object_key,
                version_id=version_id,
            )
        for silver_path in silver_paths:
            await asyncio.to_thread(
                object_store.client.remove_object, settings.minio_bucket, silver_path
            )
        async with repository.pool.acquire() as connection:
            if ingestion_ids:
                await connection.execute(
                    "DELETE FROM ingestion_manifests WHERE ingestion_id = ANY($1::uuid[])",
                    ingestion_ids,
                )
            if object_keys:
                await connection.execute(
                    """
                    DELETE FROM object_processing
                    WHERE bucket = $1 AND object_key = ANY($2::text[])
                    """,
                    settings.minio_bucket,
                    [key for key, _ in object_keys],
                )
        await rabbitmq.close()
        await repository.close()
