import hashlib
import secrets
from typing import Annotated

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from ..database import database
from ..logger import logger
from ..models import items_model
from ..schemas import ItemInDB, ItemInResponse, UserInResponse
from .user_routers import get_current_active_user


router = APIRouter(prefix="/api/v1", tags=["Business API"])
api_bearer = HTTPBearer(scheme_name="BusinessApiToken", auto_error=False)


class ApiTokenResponse(BaseModel):
    token: str


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def _business_subscription(conn, user_id: int):
    subscription = await conn.fetchrow(
        """
        SELECT s.id, s.items_count, t.items_limit,
               (s.status = 'active' AND s.start_date <= NOW()
                AND s.end_date > NOW() AND t.scope = 'business') AS eligible
        FROM subscriptions s
        JOIN tarifs t ON t.id = s.tarif_id
        WHERE s.user_id = $1
        ORDER BY s.created_at DESC, s.id DESC
        LIMIT 1
        FOR UPDATE OF s
        """,
        user_id,
    )
    if not subscription or not subscription["eligible"]:
        raise HTTPException(
            status_code=403, detail="Active Business subscription required"
        )
    return subscription


@router.post("/token", response_model=ApiTokenResponse)
async def rotate_token(
    response: Response,
    user: Annotated[UserInResponse, Depends(get_current_active_user)],
):
    """Create or rotate the current user's API token. The token is shown once."""
    token = "gt_" + secrets.token_urlsafe(32)
    async with database.pool.acquire() as conn:
        async with conn.transaction():
            active_user = await conn.fetchrow(
                "SELECT id FROM users WHERE id = $1 AND disabled = FALSE FOR UPDATE",
                user.id,
            )
            if active_user is None:
                raise HTTPException(status_code=401, detail="Inactive user")
            await _business_subscription(conn, user.id)
            await conn.execute(
                """
                INSERT INTO user_api_tokens (user_id, token_hash)
                VALUES ($1, $2)
                ON CONFLICT (user_id) DO UPDATE
                SET token_hash = EXCLUDED.token_hash, created_at = NOW()
                """,
                user.id,
                _token_hash(token),
            )
    response.headers["Cache-Control"] = "no-store"
    return ApiTokenResponse(token=token)


@router.delete("/token", status_code=204)
async def revoke_token(
    user: Annotated[UserInResponse, Depends(get_current_active_user)],
):
    """Revoke the current user's API token, even after a plan change."""
    async with database.pool.acquire() as conn:
        await conn.execute("DELETE FROM user_api_tokens WHERE user_id = $1", user.id)
    return Response(status_code=204)


@router.post("/items/batch", response_model=list[ItemInResponse], status_code=201)
async def create_api_batch(
    items: Annotated[list[ItemInDB], Body(min_length=1, max_length=100)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(api_bearer)],
):
    """Create 1–100 offers belonging to the API token's owner."""
    if not credentials or not credentials.credentials.startswith("gt_"):
        raise HTTPException(
            status_code=401,
            detail="Invalid API token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token_hash = _token_hash(credentials.credentials)
    try:
        async with database.pool.acquire() as conn:
            async with conn.transaction():
                user = await conn.fetchrow(
                    """
                    SELECT u.id FROM users u
                    JOIN user_api_tokens k ON k.user_id = u.id
                    WHERE k.token_hash = $1 AND u.disabled = FALSE
                    FOR UPDATE OF u, k
                    """,
                    token_hash,
                )
                if user is None:
                    raise HTTPException(
                        status_code=401,
                        detail="Invalid API token",
                        headers={"WWW-Authenticate": "Bearer"},
                    )
                subscription = await _business_subscription(conn, user["id"])
                count, limit = subscription["items_count"], subscription["items_limit"]
                if count is None or limit is None:
                    logger.error("Missing offer quota for subscription %s", subscription["id"])
                    raise HTTPException(status_code=500, detail="Offer quota is not configured")
                if count + len(items) > limit:
                    raise HTTPException(status_code=403, detail="Offer limit exceeded")
                return await items_model.create_batch_on_connection(conn, items, user["id"])
    except (
        asyncpg.ForeignKeyViolationError,
        asyncpg.CheckViolationError,
        asyncpg.StringDataRightTruncationError,
        asyncpg.NumericValueOutOfRangeError,
    ) as exc:
        logger.warning("API batch rejected due to invalid item data: %s", type(exc).__name__)
        raise HTTPException(status_code=422, detail="Invalid offer data") from exc
