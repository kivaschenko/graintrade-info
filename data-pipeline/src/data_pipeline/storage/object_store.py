import asyncio
from io import BytesIO
from typing import AsyncIterator

from minio import Minio
from minio.datatypes import Object

from data_pipeline.config import Settings


class ObjectStore:
    def __init__(self, settings: Settings):
        settings.require_storage()
        self.bucket = settings.minio_bucket
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key.get_secret_value(),
            secret_key=settings.minio_secret_key.get_secret_value(),
            secure=settings.minio_secure,
        )

    async def ensure_bucket(self) -> None:
        exists = await asyncio.to_thread(self.client.bucket_exists, self.bucket)
        if not exists:
            await asyncio.to_thread(self.client.make_bucket, self.bucket)

    async def put_bytes(self, object_path: str, content: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object,
            self.bucket,
            object_path,
            BytesIO(content),
            len(content),
            content_type=content_type,
        )

    async def get_bytes(self, object_path: str, version_id: str | None = None) -> bytes:
        response = await asyncio.to_thread(
            self.client.get_object,
            self.bucket,
            object_path,
            version_id=version_id,
        )
        try:
            return await asyncio.to_thread(response.read)
        finally:
            await asyncio.to_thread(response.close)
            await asyncio.to_thread(response.release_conn)

    async def list_objects(self, prefix: str) -> AsyncIterator[Object]:
        objects = iter(
            self.client.list_objects(
                self.bucket,
                prefix=prefix,
                recursive=True,
                include_version=True,
            )
        )

        def next_object() -> tuple[bool, Object | None]:
            try:
                return True, next(objects)
            except StopIteration:
                return False, None

        while True:
            exists, object_info = await asyncio.to_thread(next_object)
            if not exists:
                break
            assert object_info is not None
            yield object_info
