import json
from datetime import timedelta
from typing import Any

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message

from data_pipeline.config import Settings
from data_pipeline.messaging.topology import MINIO_EVENT_EXCHANGE, MINIO_EVENT_QUEUES

TASK_QUEUES = (
    "market.grain_prices.collect",
    "market.currency_rates.collect",
    "market.futures.collect",
    "market.data.normalize",
    "marketplace.tripoli.collect",
    "marketplace.offers.normalize",
    "analytics.calculate",
)


def exponential_retry_delay(
    base_delay_seconds: int, max_delay_seconds: int, retry_count: int
) -> int:
    if retry_count < 0:
        raise ValueError("retry_count cannot be negative")
    return min(base_delay_seconds * (2**retry_count), max_delay_seconds)


class PipelineRabbitMQ:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.connection: aio_pika.RobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.retry_exchange: aio_pika.abc.AbstractExchange | None = None
        self.dead_exchange: aio_pika.abc.AbstractExchange | None = None
        self.minio_event_exchange: aio_pika.abc.AbstractExchange | None = None

    async def connect(self) -> None:
        self.connection = await aio_pika.connect_robust(
            host=self.settings.rabbitmq_host,
            port=self.settings.rabbitmq_port,
            login=self.settings.rabbitmq_user,
            password=self.settings.rabbitmq_pass.get_secret_value(),
            virtualhost=self.settings.rabbitmq_vhost,
        )
        self.channel = await self.connection.channel(publisher_confirms=True)
        await self.channel.set_qos(prefetch_count=1)
        self.retry_exchange = await self.channel.declare_exchange(
            "pipeline.retry", ExchangeType.DIRECT, durable=True
        )
        self.dead_exchange = await self.channel.declare_exchange(
            "pipeline.dead", ExchangeType.DIRECT, durable=True
        )
        self.minio_event_exchange = await self.channel.declare_exchange(
            MINIO_EVENT_EXCHANGE, ExchangeType.TOPIC, durable=True
        )
        minio_dead_exchange = await self.channel.declare_exchange(
            "minio.events.dead", ExchangeType.DIRECT, durable=True
        )
        for name in TASK_QUEUES:
            queue = await self.channel.declare_queue(
                name,
                durable=True,
                arguments={
                    "x-dead-letter-exchange": "pipeline.dead",
                    "x-dead-letter-routing-key": f"dead.{name}",
                },
            )
            dead_queue = await self.channel.declare_queue(
                f"{name}.dead", durable=True
            )
            await dead_queue.bind(self.dead_exchange, routing_key=f"dead.{name}")
            if name == "marketplace.tripoli.collect":
                retry_queue = await self.channel.declare_queue(
                    f"{name}.retry",
                    durable=True,
                    arguments={
                        "x-dead-letter-exchange": "pipeline.retry",
                        "x-dead-letter-routing-key": name,
                    },
                )
                await retry_queue.bind(self.retry_exchange, routing_key=name)
                await queue.bind(self.retry_exchange, routing_key=name)
        for name, routing_key in MINIO_EVENT_QUEUES.items():
            queue = await self.channel.declare_queue(
                name,
                durable=True,
                arguments={
                    "x-dead-letter-exchange": "minio.events.dead",
                    "x-dead-letter-routing-key": f"dead.{name}",
                },
            )
            await queue.bind(self.minio_event_exchange, routing_key=routing_key)
            dead_queue = await self.channel.declare_queue(f"{name}.dead", durable=True)
            await dead_queue.bind(
                minio_dead_exchange, routing_key=f"dead.{name}"
            )
            retry_queue = await self.channel.declare_queue(
                f"{name}.retry",
                durable=True,
                arguments={
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": name,
                },
            )

    @staticmethod
    def _require_confirmation(result: Any) -> None:
        if result is not None and type(result).__name__ != "Ack":
            raise RuntimeError(f"RabbitMQ did not confirm publication: {result}")

    async def publish(self, queue_name: str, payload: dict[str, Any]) -> None:
        if self.channel is None:
            raise RuntimeError("RabbitMQ connection is not established.")
        result = await self.channel.default_exchange.publish(
            Message(
                body=json.dumps(payload, separators=(",", ":"), default=str).encode(),
                content_type="application/json",
                delivery_mode=DeliveryMode.PERSISTENT,
                message_id=str(payload["task_id"]),
            ),
            routing_key=queue_name,
            mandatory=True,
        )
        self._require_confirmation(result)

    async def publish_retry(
        self,
        queue_name: str,
        body: bytes,
        headers: dict[str, Any],
        delay_seconds: int,
    ) -> None:
        if self.channel is None:
            raise RuntimeError("RabbitMQ connection is not established.")
        retry_queue = await self.channel.get_queue(f"{queue_name}.retry")
        result = await self.channel.default_exchange.publish(
            Message(
                body=body,
                content_type="application/json",
                delivery_mode=DeliveryMode.PERSISTENT,
                headers=headers,
                expiration=timedelta(seconds=delay_seconds),
            ),
            routing_key=retry_queue.name,
            mandatory=True,
        )
        self._require_confirmation(result)

    async def publish_dead_letter(
        self, queue_name: str, body: bytes, headers: dict[str, Any]
    ) -> None:
        if self.channel is None:
            raise RuntimeError("RabbitMQ connection is not established.")
        dead_queue = await self.channel.get_queue(f"{queue_name}.dead")
        result = await self.channel.default_exchange.publish(
            Message(
                body=body,
                content_type="application/json",
                delivery_mode=DeliveryMode.PERSISTENT,
                headers=headers,
            ),
            routing_key=dead_queue.name,
            mandatory=True,
        )
        self._require_confirmation(result)

    async def close(self) -> None:
        if self.connection is not None:
            await self.connection.close()
