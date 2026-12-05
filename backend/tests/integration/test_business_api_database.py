import asyncio
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import asyncpg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.routers import api_integration
from app.routers.user_routers import get_current_active_user


DATABASE_URL = os.getenv("BUSINESS_API_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL, reason="BUSINESS_API_TEST_DATABASE_URL is not set"
)


@pytest.mark.asyncio
async def test_real_database_batch_quota_and_rollback(monkeypatch):
    schema = "business_api_test_" + uuid4().hex
    admin = await asyncpg.connect(DATABASE_URL)
    pool = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        pool = await asyncpg.create_pool(
            DATABASE_URL, server_settings={"search_path": f"{schema},public"}
        )
        async with pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE users (id INTEGER PRIMARY KEY, disabled BOOLEAN DEFAULT FALSE);
                CREATE TABLE tarifs (id INTEGER PRIMARY KEY, scope TEXT, items_limit INTEGER);
                CREATE TABLE subscriptions (
                    id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id),
                    tarif_id INTEGER REFERENCES tarifs(id), status TEXT,
                    start_date TIMESTAMP, end_date TIMESTAMP, created_at TIMESTAMP,
                    items_count INTEGER
                );
                CREATE TABLE categories (id INTEGER PRIMARY KEY);
                CREATE TABLE items (
                    id SERIAL PRIMARY KEY, uuid UUID DEFAULT gen_random_uuid(),
                    category_id INTEGER REFERENCES categories(id), offer_type VARCHAR(50),
                    title VARCHAR(150), description VARCHAR(600), price NUMERIC CHECK (price > 0),
                    currency VARCHAR(3), amount INTEGER, measure VARCHAR(10),
                    terms_delivery VARCHAR(50), address VARCHAR(300), country VARCHAR(150),
                    region VARCHAR(150), latitude NUMERIC, longitude NUMERIC,
                    geom geometry(POINT, 4326), created_at TIMESTAMP DEFAULT NOW()
                );
                CREATE TABLE items_users (
                    item_id INTEGER REFERENCES items(id), user_id INTEGER REFERENCES users(id)
                );
                CREATE FUNCTION increment_items_count(p_user_id INTEGER) RETURNS INTEGER AS $$
                UPDATE subscriptions SET items_count = items_count + 1
                WHERE user_id = p_user_id AND status = 'active' AND end_date > NOW()
                RETURNING items_count
                $$ LANGUAGE SQL;
                INSERT INTO users VALUES (1, FALSE);
                INSERT INTO tarifs VALUES (1, 'business', 3);
                INSERT INTO subscriptions VALUES
                    (1, 1, 1, 'active', NOW() - INTERVAL '1 day',
                     NOW() + INTERVAL '1 day', NOW(), 0);
                INSERT INTO categories VALUES (1);
            """)
            migration = Path(__file__).resolve().parents[3] / "postgres-init/migration_add_user_api_tokens.sql"
            await conn.execute(migration.read_text())
        monkeypatch.setattr(api_integration.database, "pool", pool, raising=False)
        app = FastAPI()
        app.include_router(api_integration.router)
        app.dependency_overrides[get_current_active_user] = lambda: SimpleNamespace(id=1)
        item = {
            "category_id": 1, "offer_type": "sell", "title": "Wheat",
            "description": None, "price": 100, "currency": "USD", "amount": 10,
            "measure": "tons", "terms_delivery": "EXW", "country": "Ukraine",
            "region": None,
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            token = (await client.post("/api/v1/token")).json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            invalid = await client.post(
                "/api/v1/items/batch",
                json=[item, {**item, "category_id": 999}],
                headers=headers,
            )
            assert invalid.status_code == 422
            async with pool.acquire() as conn:
                assert await conn.fetchval("SELECT COUNT(*) FROM items") == 0
                assert await conn.fetchval("SELECT items_count FROM subscriptions") == 0
            responses = await asyncio.gather(*[
                client.post("/api/v1/items/batch", json=[item, item], headers=headers)
                for _ in range(2)
            ])
            assert sorted(response.status_code for response in responses) == [201, 403]
            async with pool.acquire() as conn:
                assert await conn.fetchval("SELECT COUNT(*) FROM items_users WHERE user_id = 1") == 2
                assert await conn.fetchval("SELECT items_count FROM subscriptions") == 2
                await conn.execute("UPDATE subscriptions SET end_date = NOW() - INTERVAL '1 second'")
            assert (await client.post("/api/v1/items/batch", json=[item], headers=headers)).status_code == 403
            assert (await client.delete("/api/v1/token")).status_code == 204
            assert (await client.post("/api/v1/items/batch", json=[item], headers=headers)).status_code == 401
    finally:
        if pool is not None:
            await pool.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()
