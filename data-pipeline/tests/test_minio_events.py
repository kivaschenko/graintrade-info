import json
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import polars as pl
import pytest
from pydantic import SecretStr

from data_pipeline.config import Settings
from data_pipeline.minio_events import (
    MinioEventConsumer,
    MinioObjectProcessor,
    parse_minio_notification,
)


class FakeRepository:
    def __init__(self):
        self.states = {}
        self.manifests = []
        self.completed = []
        self.failures = []
        self.stale_keys = set()

    @staticmethod
    def key(bucket, object_key, version_id, etag):
        return bucket, object_key, version_id or "", etag

    async def claim_object(
        self, bucket, object_key, version_id, etag, dataset, source, lease_seconds
    ):
        key = self.key(bucket, object_key, version_id, etag)
        state = self.states.get(key)
        if state == "completed" or (
            state == "processing" and key not in self.stale_keys
        ):
            return None
        self.states[key] = "processing"
        self.stale_keys.discard(key)
        return uuid4()

    async def complete_object(
        self,
        claim_token,
        bucket,
        object_key,
        version_id,
        etag,
        dataset,
        source,
        ingestion_id,
        silver_path,
        record_count,
        extracted_at,
    ):
        key = self.key(bucket, object_key, version_id, etag)
        self.states[key] = "completed"
        self.completed.append((object_key, silver_path, record_count))
        self.manifests.extend(("bronze", "silver"))

    async def fail_object(self, claim_token, error):
        self.failures.append(error)

    async def reconciliation_candidate(
        self, bucket, object_key, version_id, etag, lease_seconds
    ):
        key = self.key(bucket, object_key, version_id, etag)
        return key not in self.states or key in self.stale_keys


class FakeObjectStore:
    def __init__(self, bronze_objects):
        self.bronze_objects = bronze_objects
        self.outputs = {}
        self.downloads = []

    async def get_bytes(self, object_key, version_id=None):
        self.downloads.append((object_key, version_id))
        return self.bronze_objects[object_key]

    async def put_bytes(self, object_key, content, content_type):
        self.outputs[object_key] = (content, content_type)

    async def list_objects(self, prefix):
        for key in self.bronze_objects:
            if key.startswith(prefix):
                yield SimpleNamespace(
                    is_dir=False,
                    object_name=key,
                    etag="etag-1",
                    version_id=None,
                )


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://user:pass@localhost/database",
        rabbitmq_user="test",
        rabbitmq_pass=SecretStr("test"),
        minio_endpoint="localhost:9000",
        minio_access_key=SecretStr("minio"),
        minio_secret_key=SecretStr("minio-secret"),
        minio_bucket="graintrade-data",
    )


def _snapshot() -> tuple[str, bytes]:
    ingestion_id = uuid4()
    extracted_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    offer = {
        "external_id": "offer-1",
        "source_url": "https://tripoli.land/offer-1",
        "title": "Wheat",
        "seller": "Seller",
        "location": "Region",
        "quantity_text": "100",
        "price_amount": "20",
        "price_currency": "USD",
        "published_at_text": None,
        "extracted_at": extracted_at.isoformat(),
    }
    snapshot = {
        "schema_version": 1,
        "ingestion_id": str(ingestion_id),
        "source": "tripoli.land",
        "request_url": "https://tripoli.land/",
        "extracted_at": extracted_at.isoformat(),
        "response_body": "<html/>",
        "records": [offer, {**offer, "title": "Latest wheat"}],
    }
    object_key = (
        "bronze/marketplace/source=tripoli_land/year=2026/month=12/"
        f"day=01/{ingestion_id}.json"
    )
    return object_key, json.dumps(snapshot).encode()


def _notification(object_key: str, event_name: str = "s3:ObjectCreated:Put") -> bytes:
    return json.dumps(
        {
            "Records": [
                {
                    "eventName": event_name,
                    "s3": {
                        "bucket": {"name": "graintrade-data"},
                        "object": {
                            "key": object_key.replace("/", "%2F"),
                            "eTag": '"etag-1"',
                            "versionId": "version-1",
                        },
                    },
                }
            ]
        }
    ).encode()


@pytest.mark.asyncio
async def test_minio_notification_downloads_transforms_manifests_and_deduplicates():
    object_key, snapshot = _snapshot()
    repository = FakeRepository()
    object_store = FakeObjectStore({object_key: snapshot})
    processor = MinioObjectProcessor(_settings(), repository, object_store)
    event = parse_minio_notification(_notification(object_key))[0]

    assert event.object_key == object_key
    assert event.etag == "etag-1"
    assert event.version_id == "version-1"
    assert await processor.process(event) is True
    assert await processor.process(event) is False

    silver_path = repository.completed[0][1]
    parquet, content_type = object_store.outputs[silver_path]
    frame = pl.read_parquet(BytesIO(parquet))
    assert content_type == "application/vnd.apache.parquet"
    assert frame.height == 1
    assert frame["title"].to_list() == ["Latest wheat"]
    assert repository.manifests == ["bronze", "silver"]
    assert len(object_store.downloads) == 1


@pytest.mark.asyncio
async def test_event_consumer_acknowledges_only_after_manifest_commit():
    object_key, snapshot = _snapshot()
    repository = FakeRepository()
    object_store = FakeObjectStore({object_key: snapshot})
    processor = MinioObjectProcessor(_settings(), repository, object_store)

    class Message:
        body = _notification(object_key)
        headers = None
        acknowledged = False

        async def ack(self):
            assert repository.manifests == ["bronze", "silver"]
            self.acknowledged = True

        async def reject(self, requeue):
            raise AssertionError(f"Unexpected rejection: {requeue}")

        async def nack(self, requeue):
            raise AssertionError(f"Unexpected negative acknowledgement: {requeue}")

    consumer = MinioEventConsumer(
        _settings(), SimpleNamespace(channel=None), processor
    )
    message = Message()
    await consumer.on_message(message, "bronze.marketplace.events")

    assert message.acknowledged


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("headers", "expected_transfer"),
    [
        (None, "retry"),
        ({"x-retry-count": 5}, "dead"),
    ],
)
async def test_failed_events_transfer_before_ack(headers, expected_transfer):
    object_key, _ = _snapshot()

    class FailingProcessor:
        async def process(self, event):
            raise OSError("temporary storage failure")

    class Rabbit:
        channel = object()

        def __init__(self):
            self.transfers = []

        async def publish_retry(self, queue_name, body, headers, delay):
            self.transfers.append(("retry", queue_name, headers["x-retry-count"]))

        async def publish_dead_letter(self, queue_name, body, headers):
            self.transfers.append(("dead", queue_name, headers["x-retry-count"]))

    class Message:
        body = _notification(object_key)
        acknowledged = False
        rejected = False
        negative_acknowledged = False

        def __init__(self):
            self.headers = headers

        async def ack(self):
            self.acknowledged = True

        async def reject(self, requeue):
            self.rejected = True

        async def nack(self, requeue):
            self.negative_acknowledged = True

    rabbit = Rabbit()
    consumer = MinioEventConsumer(_settings(), rabbit, FailingProcessor())
    message = Message()
    await consumer.on_message(message, "bronze.marketplace.events")

    assert rabbit.transfers == [
        (expected_transfer, "bronze.marketplace.events", 1 if headers is None else 6)
    ]
    assert message.acknowledged
    assert not message.rejected
    assert not message.negative_acknowledged


@pytest.mark.asyncio
async def test_reconciliation_recovers_an_interrupted_processing_claim():
    object_key, snapshot = _snapshot()
    repository = FakeRepository()
    store = FakeObjectStore({object_key: snapshot})
    key = repository.key("graintrade-data", object_key, None, "etag-1")
    repository.states[key] = "processing"
    repository.stale_keys.add(key)
    processor = MinioObjectProcessor(_settings(), repository, store)

    assert await processor.reconcile() == 1
    assert repository.states[key] == "completed"
    assert repository.manifests == ["bronze", "silver"]


def test_minio_notification_rejects_non_created_events():
    object_key, _ = _snapshot()

    with pytest.raises(ValueError, match="Unsupported MinIO event"):
        parse_minio_notification(_notification(object_key, "s3:ObjectRemoved:Delete"))
