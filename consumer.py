"""
events/consumer.py — Async Redis Streams consumer with consumer group support.
Supports multiple worker instances consuming from the same stream.
"""
from __future__ import annotations
import asyncio
import json
from typing import Callable, Awaitable, Optional

import redis.asyncio as aioredis

from events.schema import StoreEvent
from events.publisher import get_redis
from utils.config import REDIS_STREAM_KEY
from utils.logger import get_logger

log = get_logger(__name__)

EventHandler = Callable[[StoreEvent], Awaitable[None]]

GROUP_NAME   = "store_intelligence_group"
CONSUMER_NAME = "consumer_01"
BLOCK_MS     = 1000    # block for 1s waiting for new messages
COUNT        = 50      # read up to 50 messages per call


async def ensure_consumer_group() -> None:
    """Create the consumer group if it doesn't exist."""
    redis = await get_redis()
    try:
        await redis.xgroup_create(
            REDIS_STREAM_KEY, GROUP_NAME, id="0", mkstream=True
        )
        log.info("consumer_group.created", group=GROUP_NAME)
    except aioredis.ResponseError as e:
        if "BUSYGROUP" in str(e):
            log.debug("consumer_group.exists", group=GROUP_NAME)
        else:
            raise


async def consume_events(
    handler: EventHandler,
    consumer_name: str = CONSUMER_NAME,
    stop_event: Optional[asyncio.Event] = None,
) -> None:
    """
    Continuously consume events from Redis Streams.
    Calls `handler` for each deserialized StoreEvent.
    Acknowledges messages after successful processing.
    """
    await ensure_consumer_group()
    redis = await get_redis()
    log.info("consumer.started", consumer=consumer_name, stream=REDIS_STREAM_KEY)

    while not (stop_event and stop_event.is_set()):
        try:
            messages = await redis.xreadgroup(
                GROUP_NAME,
                consumer_name,
                {REDIS_STREAM_KEY: ">"},
                count=COUNT,
                block=BLOCK_MS,
            )

            if not messages:
                continue

            for _stream, entries in messages:
                for entry_id, fields in entries:
                    try:
                        raw = fields.get("data", "{}")
                        event = StoreEvent.model_validate_json(raw)
                        await handler(event)
                        await redis.xack(REDIS_STREAM_KEY, GROUP_NAME, entry_id)
                    except Exception as exc:
                        log.error(
                            "consumer.handler_error",
                            entry_id=entry_id,
                            error=str(exc),
                        )
                        # Leave message unacknowledged for retry / DLQ

        except aioredis.RedisError as exc:
            log.error("consumer.redis_error", error=str(exc))
            await asyncio.sleep(2)
        except asyncio.CancelledError:
            break

    log.info("consumer.stopped", consumer=consumer_name)
