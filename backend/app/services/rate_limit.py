"""Atomic Redis Lua sliding-window rate limiter."""

import time
import uuid

from redis.asyncio import Redis

# KEYS[1]: sorted set key
# ARGV[1]: current timestamp in ms
# ARGV[2]: window size in ms
# ARGV[3]: max allowed attempts
# ARGV[4]: unique member id for this attempt
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
    return 0
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return 1
"""


async def check_sliding_window(
    redis_client: Redis,
    key: str,
    *,
    limit: int,
    window_seconds: int,
) -> bool:
    """Return True if request is allowed, False if rate limit exceeded."""
    now_ms = int(time.time() * 1000)
    window_ms = window_seconds * 1000
    member = f"{now_ms}-{uuid.uuid4().hex}"
    allowed = await redis_client.eval(  # type: ignore[misc]
        _SLIDING_WINDOW_LUA,
        1,
        key,
        str(now_ms),
        str(window_ms),
        str(limit),
        member,
    )
    return int(allowed) == 1
