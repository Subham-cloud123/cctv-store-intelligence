"""
events/publisher.py — Async Redis Streams event publisher.
Publishes StoreEvent instances to the configured stream with retry logic.
"""
from __future__ import annotations
import asyncio
import json
from typing import Optional

import redis.asyncio as aioredis

from events.schema import StoreEvent
from utils.config import REDIS_HOST, REDIS_PORT, REDIS_STREAM_KEY, REDIS_MAX_LEN
from utils.logger import get_logger

log = get_logger(__name__)

_redis: Optional[aioredis.Redis] = None
_MAX_RETRIES = 3
_RETRY_DELAY = 0.5


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_keepalive=True,
        )
    return _redis


async def publish_event(event: StoreEvent) -> Optional[str]:
    """
    Publish a StoreEvent to Redis Streams.
    Returns the stream entry ID on success, None on failure.
    Retries up to _MAX_RETRIES times with exponential backoff.
    """
    payload = event.model_dump_json()
    redis = await get_redis()

    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            entry_id = await redis.xadd(
                REDIS_STREAM_KEY,
                {"data": payload, "event_type": event.event_type},
                maxlen=REDIS_MAX_LEN,
                approximate=True,
            )
            log.debug(
                "event.published",
                event_id=event.event_id,
                event_type=event.event_type,
                entry_id=entry_id,
            )
            return entry_id
        except aioredis.RedisError as exc:
            log.warning(
                "event.publish_failed",
                attempt=attempt,
                event_id=event.event_id,
                error=str(exc),
            )
            if attempt < _MAX_RETRIES:
                await asyncio.sleep(_RETRY_DELAY * attempt)

    log.error("event.publish_dropped", event_id=event.event_id)
    return None


async def publish_batch(events: list[StoreEvent]) -> list[Optional[str]]:
    """Publish multiple events concurrently."""
    return await asyncio.gather(*[publish_event(e) for e in events])


async def close_publisher() -> None:
    global _redis
    if _redis:
        await _redis.aclose()
        _redis = None
        log.info("publisher.closed")
