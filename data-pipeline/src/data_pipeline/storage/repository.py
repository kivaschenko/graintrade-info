from datetime import datetime
from uuid import UUID, uuid4

import asyncpg

from data_pipeline.contracts import PipelineTask


class PipelineRepository:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    @classmethod
    async def connect(cls, database_url: str) -> "PipelineRepository":
        pool = await asyncpg.create_pool(database_url, min_size=1, max_size=5)
        return cls(pool)

    async def close(self) -> None:
        await self.pool.close()

    async def claim_task(self, task: PipelineTask) -> bool:
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    """
                    INSERT INTO pipeline_jobs
                        (id, job_type, source, status, scheduled_at)
                    VALUES ($1, $2, $3, 'running', $4)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    task.task_id,
                    task.task_type,
                    task.source,
                    task.scheduled_at,
                )
                row = await connection.fetchrow(
                    """
                    INSERT INTO pipeline_tasks
                        (id, job_id, task_type, status, retry_count, started_at)
                    VALUES ($1, $1, $2, 'running', 0, NOW())
                    ON CONFLICT (id) DO UPDATE
                    SET status = 'running', started_at = NOW(), finished_at = NULL
                    WHERE pipeline_tasks.status <> 'completed'
                    RETURNING id
                    """,
                    task.task_id,
                    task.task_type,
                )
                if row is None:
                    return False
                await connection.execute(
                    """
                    UPDATE pipeline_jobs
                    SET status = 'running', started_at = COALESCE(started_at, NOW()),
                        finished_at = NULL
                    WHERE id = $1
                    """,
                    task.task_id,
                )
                return True

    async def complete_task(
        self,
        task_id: UUID,
        dataset: str,
        source: str,
        ingestion_id: UUID,
        bronze_path: str,
        record_count: int,
        extracted_at: datetime,
    ) -> None:
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    """
                    INSERT INTO ingestion_manifests
                        (ingestion_id, dataset, source, layer, object_path,
                         schema_version, record_count, extracted_at)
                    VALUES ($1, $2, $3, 'bronze', $4, 1, $5, $6)
                    ON CONFLICT (ingestion_id, layer) DO NOTHING
                    """,
                    ingestion_id,
                    dataset,
                    source,
                    bronze_path,
                    record_count,
                    extracted_at,
                )
                await connection.execute(
                    """
                    UPDATE pipeline_tasks
                    SET status = 'completed', finished_at = NOW(), error_message = NULL
                    WHERE id = $1
                    """,
                    task_id,
                )
                await connection.execute(
                    """
                    UPDATE pipeline_jobs
                    SET status = 'completed', finished_at = NOW(), error_message = NULL
                    WHERE id = $1
                    """,
                    task_id,
                )

    async def claim_object(
        self,
        bucket: str,
        object_key: str,
        version_id: str | None,
        etag: str,
        dataset: str,
        source: str,
        lease_seconds: int,
    ) -> UUID | None:
        claim_token = uuid4()
        async with self.pool.acquire() as connection:
            row = await connection.fetchrow(
                """
                INSERT INTO object_processing
                    (bucket, object_key, version_id, etag, dataset, source,
                     status, attempt_count, processing_started_at, claim_token)
                VALUES ($1, $2, COALESCE($3, ''), $4, $5, $6,
                        'processing', 1, NOW(), $7)
                ON CONFLICT (bucket, object_key, version_id, etag) DO UPDATE
                SET etag = EXCLUDED.etag, dataset = EXCLUDED.dataset,
                    source = EXCLUDED.source, status = 'processing',
                    attempt_count = object_processing.attempt_count + 1,
                    processing_started_at = NOW(), completed_at = NULL,
                    last_error = NULL, claim_token = EXCLUDED.claim_token,
                    updated_at = NOW()
                WHERE object_processing.status <> 'completed'
                  AND (object_processing.status <> 'processing'
                       OR object_processing.processing_started_at
                          < NOW() - ($8 * INTERVAL '1 second'))
                RETURNING claim_token
                """,
                bucket,
                object_key,
                version_id,
                etag,
                dataset,
                source,
                claim_token,
                lease_seconds,
            )
        return row["claim_token"] if row else None

    async def reconciliation_candidate(
        self,
        bucket: str,
        object_key: str,
        version_id: str | None,
        etag: str,
        lease_seconds: int,
    ) -> bool:
        async with self.pool.acquire() as connection:
            return await connection.fetchval(
                """
                SELECT NOT EXISTS (
                    SELECT 1 FROM object_processing
                    WHERE bucket = $1 AND object_key = $2
                      AND version_id = COALESCE($3, '')
                      AND etag = $4
                      AND (status = 'completed'
                           OR (status = 'processing'
                               AND processing_started_at >=
                                   NOW() - ($5 * INTERVAL '1 second'))
                           OR (status = 'failed'
                               AND updated_at >=
                                   NOW() - ($5 * INTERVAL '1 second')))
                )
                """,
                bucket,
                object_key,
                version_id,
                etag,
                lease_seconds,
            )

    async def complete_object(
        self,
        claim_token: UUID,
        bucket: str,
        object_key: str,
        version_id: str | None,
        etag: str,
        dataset: str,
        source: str,
        ingestion_id: UUID,
        silver_path: str,
        record_count: int,
        extracted_at: datetime,
    ) -> None:
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                for layer, path in (
                    ("bronze", object_key),
                    ("silver", silver_path),
                ):
                    await connection.execute(
                        """
                        INSERT INTO ingestion_manifests
                            (ingestion_id, dataset, source, layer, object_path,
                             schema_version, record_count, extracted_at)
                        VALUES ($1, $2, $3, $4, $5, 1, $6, $7)
                        ON CONFLICT (ingestion_id, layer) DO UPDATE
                        SET dataset = EXCLUDED.dataset, source = EXCLUDED.source,
                            object_path = EXCLUDED.object_path,
                            record_count = EXCLUDED.record_count,
                            extracted_at = EXCLUDED.extracted_at
                        """,
                        ingestion_id,
                        dataset,
                        source,
                        layer,
                        path,
                        record_count,
                        extracted_at,
                    )
                result = await connection.execute(
                    """
                    UPDATE object_processing
                    SET status = 'completed', silver_path = $2,
                        completed_at = NOW(), processing_started_at = NULL,
                        claim_token = NULL, last_error = NULL, updated_at = NOW()
                    WHERE claim_token = $1 AND bucket = $3 AND object_key = $4
                      AND version_id = COALESCE($5, '') AND etag = $6
                      AND status = 'processing'
                    """,
                    claim_token,
                    silver_path,
                    bucket,
                    object_key,
                    version_id,
                    etag,
                )
                if result != "UPDATE 1":
                    raise RuntimeError("Object processing claim was lost before commit.")

    async def fail_object(self, claim_token: UUID, error: str) -> None:
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                UPDATE object_processing
                SET status = 'failed', processing_started_at = NULL,
                    claim_token = NULL, last_error = $2, updated_at = NOW()
                WHERE claim_token = $1 AND status = 'processing'
                """,
                claim_token,
                error[:4000],
            )

    async def fail_task(self, task_id: UUID, retry_count: int, error: str) -> None:
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    """
                    UPDATE pipeline_tasks
                    SET status = 'retrying', retry_count = $2, error_message = $3
                    WHERE id = $1
                    """,
                    task_id,
                    retry_count,
                    error[:4000],
                )
                await connection.execute(
                    """
                    UPDATE pipeline_jobs SET status = 'retrying', error_message = $2
                    WHERE id = $1
                    """,
                    task_id,
                    error[:4000],
                )

    async def dead_letter_task(self, task_id: UUID, retry_count: int, error: str) -> None:
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    """
                    UPDATE pipeline_tasks
                    SET status = 'failed', retry_count = $2, finished_at = NOW(),
                        error_message = $3
                    WHERE id = $1
                    """,
                    task_id,
                    retry_count,
                    error[:4000],
                )
                await connection.execute(
                    """
                    UPDATE pipeline_jobs
                    SET status = 'failed', finished_at = NOW(), error_message = $2
                    WHERE id = $1
                    """,
                    task_id,
                    error[:4000],
                )
