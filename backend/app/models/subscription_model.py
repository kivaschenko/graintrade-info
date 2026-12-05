import uuid
from datetime import datetime, timedelta

from ..database import database
from ..schemas import (
    SubscriptionInDB,
    SubscriptionInResponse,
    TarifInResponse,
)
from ..utils.metrics import set_active_subscriptions


async def _refresh_active_gauge(connection):
    try:
        total = await connection.fetchval(
            """
            SELECT COUNT(*)
            FROM subscriptions
            WHERE status = 'active'
              AND (end_date IS NULL OR end_date > CURRENT_TIMESTAMP)
            """
        )
        set_active_subscriptions(int(total or 0))
    except Exception:
        # Metrics must not break business logic
        pass


# -------------------
# CRUD operations for Subscription
async def create(subscription: SubscriptionInDB) -> SubscriptionInResponse:
    query = """
        INSERT INTO subscriptions (
            user_id,
            tarif_id,
            start_date,
            end_date,
            order_id,
            status,
            provider,
            provider_payment_token,
            is_trial,
            trial_expires_at
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
        RETURNING id, user_id, tarif_id, start_date, end_date, order_id, status, provider, provider_payment_token, is_trial, trial_expires_at, created_at
    """
    if subscription.order_id is None:
        subscription.order_id = (
            "order_" + str(subscription.user_id) + "_" + str(subscription.tarif_id)
        )
    async with database.pool.acquire() as connection:
        row = await connection.fetchrow(
            query,
            subscription.user_id,
            subscription.tarif_id,
            subscription.start_date,
            subscription.end_date,
            subscription.order_id,
            subscription.status,
            subscription.provider,
            subscription.provider_payment_token,
            subscription.is_trial,
            subscription.trial_expires_at,
        )
        new_subscription = SubscriptionInResponse(**row)
        try:
            await _refresh_active_gauge(connection)
        except Exception:
            pass
        return new_subscription


async def create_free_subscription(user_id: int) -> SubscriptionInResponse:
    order_id = str(uuid.uuid4())
    query = """
        INSERT INTO subscriptions (
            user_id,
            tarif_id,
            start_date,
            end_date,
            order_id,
            status,
            is_trial,
            trial_expires_at
        )
        SELECT $1, id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP + INTERVAL '30 days', $2, 'active', FALSE, NULL
        FROM tarifs 
        WHERE scope = 'free'
        LIMIT 1
        RETURNING id, user_id, tarif_id, start_date, end_date, order_id, status, is_trial, trial_expires_at, created_at
    """
    async with database.pool.acquire() as connection:
        async with connection.transaction():
            try:
                row = await connection.fetchrow(query, user_id, order_id)
                if row is None:
                    raise ValueError("No free tarif found")
                subscription = SubscriptionInResponse(**row)
                try:
                    await _refresh_active_gauge(connection)
                except Exception:
                    pass
                return subscription
            except Exception as e:
                raise ValueError(f"Failed to create subscription: {str(e)}")


async def create_trial_subscription(
    user_id: int,
    scope: str = "premium",
    trial_days: int = 7,
) -> SubscriptionInResponse:
    order_id = f"trial-{uuid.uuid4()}"
    start_date = datetime.utcnow()
    trial_expires = start_date + timedelta(days=trial_days)

    async with database.pool.acquire() as connection:
        async with connection.transaction():
            tarif_row = await connection.fetchrow(
                "SELECT id FROM tarifs WHERE scope = $1 LIMIT 1", scope
            )
            if tarif_row is None:
                raise ValueError(f"Tarif with scope '{scope}' not found")

            insert_query = """
                INSERT INTO subscriptions (
                    user_id,
                    tarif_id,
                    start_date,
                    end_date,
                    order_id,
                    status,
                    provider,
                    provider_payment_token,
                    is_trial,
                    trial_expires_at
                )
                VALUES ($1, $2, $3, $4, $5, 'active', 'trial', NULL, TRUE, $4)
                RETURNING id, user_id, tarif_id, start_date, end_date, order_id, status,
                          provider, provider_payment_token, is_trial, trial_expires_at, created_at
            """
            row = await connection.fetchrow(
                insert_query,
                user_id,
                tarif_row["id"],
                start_date,
                trial_expires,
                order_id,
            )

            # Deactivate other active subscriptions for the user
            await connection.execute(
                """
                    UPDATE subscriptions
                    SET status = 'inactive'
                    WHERE user_id = $1 AND status = 'active' AND id <> $2
                """,
                user_id,
                row["id"],
            )

            subscription = SubscriptionInResponse(**row)
            try:
                await _refresh_active_gauge(connection)
            except Exception:
                pass

            return subscription


async def update_status_by_order_id(
    status: str, order_id: str, payment_record: dict | None = None
) -> SubscriptionInResponse:
    if status not in ["active", "inactive", "expired"]:
        raise ValueError(
            "Invalid status value. Must be 'active', 'inactive', or 'expired'."
        )
    payment_id = payment_record.get("id") if payment_record else None
    query = """
        UPDATE subscriptions
        SET status = $1,
            payment_id = $2::integer
        WHERE order_id = $3
        RETURNING id, user_id, tarif_id, start_date, end_date, order_id, status,
                  created_at, provider, provider_payment_token, is_trial, trial_expires_at
"""
    clean_query = """
        UPDATE subscriptions
        SET status = 'inactive'
        WHERE user_id = $1 AND order_id <> $2 AND status = 'active'
"""
    async with database.pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(query, status, payment_id, order_id)
            if row is None:
                raise ValueError("Subscription with the given order_id does not exist.")
            # Clean up other subscriptions for the same user
            user_id = row["user_id"]
            await conn.execute(clean_query, user_id, order_id)
        await _refresh_active_gauge(conn)
        return SubscriptionInResponse(**row)


async def get_by_id(subscription_id: int) -> SubscriptionInResponse:
    query = """
        SELECT id, user_id, tarif_id, start_date, end_date, status, created_at, provider, provider_payment_token, is_trial, trial_expires_at
        FROM subscriptions
        WHERE id = $1
    """
    query_tarif = """
        SELECT id, name, description, price, currency, scope, terms, ua_name, ua_description, ua_price, ua_currency, ua_terms,
        FROM tarifs
        WHERE id = $1
    """
    async with database.pool.acquire() as connection:
        row = await connection.fetchrow(query, subscription_id)
        subscription = SubscriptionInResponse(**row)
        tarif_row = await connection.fetchrow(query_tarif, subscription.tarif_id)
        if tarif_row is not None:
            subscription.tarif = TarifInResponse(**tarif_row)
        return subscription


async def get_by_order_id(order_id: str) -> SubscriptionInResponse | None:
    query = """
        SELECT id, user_id, tarif_id, start_date, end_date, order_id, status, created_at,
               provider, provider_payment_token, is_trial, trial_expires_at
        FROM subscriptions
        WHERE order_id = $1
        LIMIT 1
    """
    async with database.pool.acquire() as connection:
        row = await connection.fetchrow(query, order_id)
        if row is None:
            return None
        return SubscriptionInResponse(**row)


async def delete(subscription_id: int) -> None:
    query = "UPDATE subscriptions SET status = 'inactive' WHERE id = $1"
    async with database.pool.acquire() as connection:
        await connection.execute(query, subscription_id)
        await _refresh_active_gauge(connection)


async def get_by_user_id(user_id: int) -> SubscriptionInResponse:
    query = """
        SELECT id, user_id, tarif_id, start_date, end_date, order_id, status, created_at, provider, provider_payment_token, is_trial, trial_expires_at
        FROM subscriptions
        WHERE user_id = $1
        ORDER BY
            CASE
                WHEN status = 'active'
                    AND (end_date IS NULL OR end_date > CURRENT_TIMESTAMP)
                THEN 0
                ELSE 1
            END,
            created_at DESC
        LIMIT 1
    """
    query_tarif = """
        SELECT id, name, description, price, currency, scope, terms, ua_name, ua_description, ua_price, ua_currency, ua_terms,
        items_limit, map_views_limit, geo_search_limit, navigation_limit, created_at 
        FROM tarifs
        WHERE id = $1
    """
    async with database.pool.acquire() as connection:
        row = await connection.fetchrow(query, user_id)
        subscription = SubscriptionInResponse(**row)
        tarif_row = await connection.fetchrow(query_tarif, subscription.tarif_id)
        if tarif_row is not None:
            subscription.tarif = TarifInResponse(**tarif_row)
        return subscription


async def get_subscription_usage_for_user(user_id: int):
    query = "SELECT * FROM get_subscription_usage($1)"
    async with database.pool.acquire() as connection:
        row = await connection.fetchrow(query, user_id)
        return row


# --------------------------------------------------------------------------------------------
# Update counters for Subscription: items_count, map_views, geo_search_count, navigation_count


async def increment_map_views(user_id: int):
    query = "SELECT increment_map_views($1)"
    async with database.pool.acquire() as conn:
        updated_counter = await conn.fetchval(query, user_id)
        return updated_counter


async def increment_geo_search_count(user_id: int):
    query = "SELECT increment_geo_search_count($1)"
    async with database.pool.acquire() as conn:
        updated_counter = await conn.fetchval(query, user_id)
        return updated_counter


async def increment_navigation_count(user_id: int):
    query = "SELECT increment_navigation_count($1)"
    async with database.pool.acquire() as conn:
        updated_counter = await conn.fetchval(query, user_id)
        return updated_counter
