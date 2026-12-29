from datetime import datetime, timezone

import polars as pl

from data_pipeline.contracts import PipelineTask, TripoliOffer
from data_pipeline.messaging.rabbitmq import exponential_retry_delay
from data_pipeline.transform import parquet_bytes as _parquet_bytes


def test_pipeline_task_round_trips_through_json() -> None:
    task = PipelineTask(
        task_type="marketplace.tripoli.collect",
        source="tripoli.land",
        scheduled_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
    )

    assert PipelineTask.model_validate_json(task.model_dump_json()) == task


def test_exponential_retry_delay_is_capped() -> None:
    assert exponential_retry_delay(5, 20, 0) == 5
    assert exponential_retry_delay(5, 20, 1) == 10
    assert exponential_retry_delay(5, 20, 4) == 20


def test_parquet_output_uses_declared_types_and_supports_empty_batches() -> None:
    offer = TripoliOffer(
        external_id="offer-1",
        source_url="https://tripoli.land/offer-1",
        title="Wheat",
        extracted_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
    )

    frame = pl.read_parquet(_parquet_bytes([offer]))
    empty_frame = pl.read_parquet(_parquet_bytes([]))

    assert frame.schema["external_id"] == pl.String
    assert frame.schema["price_amount"] == pl.Decimal(precision=24, scale=6)
    assert frame.height == 1
    assert empty_frame.schema == frame.schema
    assert empty_frame.is_empty()
