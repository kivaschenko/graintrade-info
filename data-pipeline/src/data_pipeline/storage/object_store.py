import asyncio
from io import BytesIO

from minio import Minio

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
