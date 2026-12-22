import math
from uuid import uuid4
from datetime import datetime, timezone

# Redis serializes both quota checks with the corresponding writes.
ADMIT = """
local now = redis.call('TIME')
local seconds = tonumber(now[1])
local timestamp = seconds + tonumber(now[2]) / 1000000
local day = math.floor(seconds / 86400)
local key = KEYS[2] .. day
local reset = (day + 1) * 86400
local previous = redis.call('HMGET', KEYS[1], 'tokens', 'timestamp')
local burst, refill = tonumber(ARGV[1]), tonumber(ARGV[2])
local tokens = math.min(burst, (tonumber(previous[1]) or burst) +
    math.max(0, timestamp - (tonumber(previous[2]) or timestamp)) * refill)
if tokens < 1 then return {'rate_limit', math.ceil((1 - tokens) / refill), ''} end
local usage = tonumber(redis.call('HGET', key, 'used') or '0')
local active = tonumber(redis.call('HGET', key, 'reserved') or '0')
local reservation = tonumber(ARGV[4])
if usage + active + reservation > tonumber(ARGV[3]) then
    return {'budget_exhausted', reset - seconds, ''}
end
redis.call('HSET', KEYS[1], 'tokens', tokens - 1, 'timestamp', timestamp)
redis.call('EXPIRE', KEYS[1], math.ceil(burst / refill) + 1)
redis.call('HINCRBY', key, 'reserved', reservation)
redis.call('HSET', key, 'r:' .. ARGV[5], reservation)
redis.call('EXPIREAT', key, reset + 86400)
return {'ok', 0, key}
"""

SETTLE = """
local field = 'r:' .. ARGV[1]
local amount = redis.call('HGET', KEYS[1], field)
if not amount then return 0 end
redis.call('HINCRBY', KEYS[1], 'reserved', -tonumber(amount))
redis.call('HINCRBY', KEYS[1], 'used', tonumber(ARGV[2]))
redis.call('HDEL', KEYS[1], field)
return 1
"""


class Quota:
    def __init__(self, redis):
        self.redis = redis

    async def reserve(self, team, amount):
        reservation = uuid4().hex
        status, retry, key = await self.redis.eval(
            ADMIT, 2, f"nx:rate:{team.id}", f"nx:budget:{team.id}:",
            team.burst, team.per_minute / 60, team.budget, amount, reservation,
        )
        return ('rate_limit' if status == 'rate_limit' else 'budget_exhausted' if status == 'budget_exhausted' else key), retry, reservation

    async def settle(self, key, reservation, usage):
        await self.redis.eval(SETTLE, 1, key, reservation, usage)

    async def status(self, team, epoch):
        day = math.floor(epoch / 86400)
        used, reserved = await self.redis.hmget(f"nx:budget:{team.id}:{day}", "used", "reserved")
        reset = datetime.fromtimestamp((day + 1) * 86400, timezone.utc).isoformat()
        return int(used or 0), int(reserved or 0), reset
