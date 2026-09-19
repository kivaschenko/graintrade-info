# app/database.py
from pathlib import Path
import os
import asyncpg
import redis
from dotenv import load_dotenv

from .logger import logger


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL not defined!")

class Database:
    def __init__(self, database_url: str):
        self.database_url = database_url

    async def connect(self):
        logger.info("Connecting to the database...")
        try:
            self.pool = await asyncpg.create_pool(
                dsn=self.database_url, min_size=10, max_size=10, max_queries=50000
            )
            logger.info(f"Created Pool for DB: {self.pool}")
        except Exception as e:
            logger.error(f"Failed to connect to the database: {e}")
            raise

    async def disconnect(self):
        try:
            await self.pool.close()
            logger.info("Disconnected from the DB...")
        except Exception as e:
            logger.error(f"Failed to disconnect from the database: {e}")
            raise


if DATABASE_URL:
    database = Database(DATABASE_URL)
else:
    raise ValueError("DATABASE_URL not defined!")

# ---------------------
# Redis connector

REDIS_URL = os.getenv("REDIS_URL")


class RedisDB:
    def __init__(self, redis_url: str):
        self.redis_url = redis_url

    def connect(self):
        self.pool = redis.ConnectionPool().from_url(self.redis_url)
        logger.info(f"Created Pool for Redis: {self.pool}")

    def disconnect(self):
        self.pool.close()
        logger.info("Closed Redis connection...")


if REDIS_URL:
    redis_db = RedisDB(redis_url=REDIS_URL)
else:
    raise ValueError("REDIS_URL not defined!")
