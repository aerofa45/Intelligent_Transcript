import time

from fastapi import HTTPException, Request
from redis.asyncio import Redis

from app.core.config import get_settings


async def enforce_rate_limit(request: Request) -> None:
    settings = get_settings()
    redis: Redis = request.app.state.redis
    identity = request.client.host if request.client else "unknown"
    key = f"rl:{identity}:{int(time.time() // 60)}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, 70)
    if count > settings.rate_limit_per_minute:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
