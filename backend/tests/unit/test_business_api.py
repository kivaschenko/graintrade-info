from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import asyncpg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.routers import api_integration
from app.routers.user_routers import get_current_active_user


ITEM = {
    "category_id": 1,
    "offer_type": "sell",
    "title": "Wheat",
    "description": None,
    "price": 100,
    "currency": "USD",
    "amount": 10,
    "measure": "tons",
    "terms_delivery": "EXW",
    "country": "Ukraine",
    "region": None,
}


class FakeConnection:
    def __init__(self):
        self.tokens = {}
        self.subscriptions = {1: {"id": 10, "eligible": True, "items_count": 0, "items_limit": 3}}
        self.disabled = set()
        self.items = []

    def acquire(self):
        return self

    def transaction(self):
        return FakeTransaction(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def fetchrow(self, query, *args):
        if "FROM users u" in query:
            for user_id, token_hash in self.tokens.items():
                if token_hash == args[0] and user_id not in self.disabled:
                    return {"id": user_id}
            return None
        if "SELECT id FROM users" in query:
            return None if args[0] in self.disabled else {"id": args[0]}
        if "FROM subscriptions s" in query:
            return self.subscriptions.get(args[0])
        if "INSERT INTO items " in query:
            if args[0] == 999:
                raise asyncpg.ForeignKeyViolationError("invalid category")
            item = dict(zip(
                ["category_id", "offer_type", "title", "description", "price", "currency",
                 "amount", "measure", "terms_delivery", "address", "country", "region",
                 "latitude", "longitude"],
                args,
            ))
            item.update(id=len(self.items) + 1, uuid=uuid4(), created_at=datetime.now())
            self.items.append(item)
            return item
        raise AssertionError(query)

    async def execute(self, query, *args):
        if "INSERT INTO user_api_tokens" in query:
            self.tokens[args[0]] = args[1]
        elif "DELETE FROM user_api_tokens" in query:
            self.tokens.pop(args[0], None)
        elif "increment_items_count" in query:
            self.subscriptions[args[0]]["items_count"] += 1
        elif "INSERT INTO items_users" not in query:
            raise AssertionError(query)


class FakeTransaction:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        self.state = deepcopy((self.conn.tokens, self.conn.subscriptions, self.conn.items))

    async def __aexit__(self, exc_type, exc, tb):
        if exc_type:
            self.conn.tokens, self.conn.subscriptions, self.conn.items = self.state


@pytest.fixture
async def setup_api(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(api_integration.database, "pool", conn, raising=False)
    app = FastAPI()
    app.include_router(api_integration.router)
    app.dependency_overrides[get_current_active_user] = lambda: SimpleNamespace(id=1)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, conn


@pytest.mark.asyncio
async def test_rotation_revocation_and_owner(setup_api):
    client, conn = setup_api
    response = await client.post("/api/v1/token")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    first = response.json()["token"]
    assert first not in conn.tokens.values()
    second = (await client.post("/api/v1/token")).json()["token"]
    assert first != second
    assert (await client.post("/api/v1/items/batch", json=[ITEM], headers={"Authorization": f"Bearer {first}"})).status_code == 401
    result = await client.post("/api/v1/items/batch", json=[ITEM, ITEM], headers={"Authorization": f"Bearer {second}"})
    assert result.status_code == 201
    assert [item["user_id"] for item in result.json()] == [1, 1]
    assert conn.subscriptions[1]["items_count"] == 2
    assert (await client.delete("/api/v1/token")).status_code == 204
    assert (await client.post("/api/v1/items/batch", json=[ITEM], headers={"Authorization": f"Bearer {second}"})).status_code == 401


@pytest.mark.asyncio
async def test_batch_quota_and_atomic_invalid_item(setup_api):
    client, conn = setup_api
    token = (await client.post("/api/v1/token")).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert (await client.post("/api/v1/items/batch", json=[ITEM] * 4, headers=headers)).status_code == 403
    assert (await client.post("/api/v1/items/batch", json=[ITEM, {**ITEM, "category_id": 999}], headers=headers)).status_code == 422
    assert conn.items == []
    assert conn.subscriptions[1]["items_count"] == 0
    assert (await client.post("/api/v1/items/batch", json=[ITEM] * 3, headers=headers)).status_code == 201
    assert (await client.post("/api/v1/items/batch", json=[ITEM], headers=headers)).status_code == 403
    assert len(conn.items) == 3


@pytest.mark.asyncio
async def test_business_access_and_input_validation(setup_api):
    client, conn = setup_api
    conn.subscriptions[1]["eligible"] = False
    assert (await client.post("/api/v1/token")).status_code == 403
    conn.subscriptions[1]["eligible"] = True
    token = (await client.post("/api/v1/token")).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert (await client.post("/api/v1/items/batch", json=[], headers=headers)).status_code == 422
    assert (await client.post("/api/v1/items/batch", json=[ITEM] * 101, headers=headers)).status_code == 422
    assert (await client.post("/api/v1/items/batch", json=[ITEM])).status_code == 401
    conn.subscriptions[1]["eligible"] = False
    assert (await client.post("/api/v1/items/batch", json=[ITEM], headers=headers)).status_code == 403
    assert (await client.delete("/api/v1/token")).status_code == 204
    conn.subscriptions[1]["eligible"] = True
    token = (await client.post("/api/v1/token")).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    conn.disabled.add(1)
    assert (await client.post("/api/v1/items/batch", json=[ITEM], headers=headers)).status_code == 401
    assert (await client.post("/api/v1/token")).status_code == 401


@pytest.mark.asyncio
async def test_batch_is_owned_by_token_user(setup_api):
    client, conn = setup_api
    token = "gt_second_users_token"
    conn.tokens[2] = api_integration._token_hash(token)
    conn.subscriptions[2] = {"id": 20, "eligible": True, "items_count": 0, "items_limit": 3}
    response = await client.post(
        "/api/v1/items/batch",
        json=[ITEM],
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    assert response.json()[0]["user_id"] == 2
    assert conn.subscriptions[2]["items_count"] == 1
    assert conn.subscriptions[1]["items_count"] == 0
