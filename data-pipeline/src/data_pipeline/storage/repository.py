from datetime import datetime
from uuid import UUID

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
        object_paths: tuple[str, str],
        record_count: int,
        extracted_at: datetime,
    ) -> None:
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                for layer, object_path in zip(("bronze", "silver"), object_paths):
                    await connection.execute(
                        """
                        INSERT INTO ingestion_manifests
                            (ingestion_id, dataset, source, layer, object_path,
                             schema_version, record_count, extracted_at)
                        VALUES ($1, $2, $3, $4, $5, 1, $6, $7)
                        ON CONFLICT (ingestion_id, layer) DO NOTHING
                        """,
                        ingestion_id,
                        dataset,
                        source,
                        layer,
                        object_path,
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
