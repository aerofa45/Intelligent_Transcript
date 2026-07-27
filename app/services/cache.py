import hashlib
import json
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.metrics import CACHE_OPERATIONS


def cache_key(namespace: str, *parts: object) -> str:
    normalized = json.dumps(parts, sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(normalized.encode()).hexdigest()
    return f"video-knowledge:{namespace}:{digest}"


async def get_cached_json(redis: Redis, namespace: str, key: str) -> Any | None:
    try:
        value = await redis.get(key)
    except RedisError:
        CACHE_OPERATIONS.labels(namespace, "error").inc()
        return None
    if value is None:
        CACHE_OPERATIONS.labels(namespace, "miss").inc()
        return None
    CACHE_OPERATIONS.labels(namespace, "hit").inc()
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        CACHE_OPERATIONS.labels(namespace, "invalid").inc()
        await redis.delete(key)
        return None


async def set_cached_json(
    redis: Redis, namespace: str, key: str, value: Any, ttl_seconds: int
) -> None:
    try:
        await redis.set(key, json.dumps(value, default=str), ex=ttl_seconds)
        CACHE_OPERATIONS.labels(namespace, "write").inc()
    except RedisError:
        CACHE_OPERATIONS.labels(namespace, "error").inc()
