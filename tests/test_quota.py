import asyncio
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from gateway.quota import Quota


class MemoryRedis:
    def __init__(self):
        self.values = {
            "nx:stats:20833": {"total": 5, "fallbacks": 1},
            "nx:history": ["{\"id\":\"before-migration\"}"],
        }
        self.locks = {}
        self.now = 1_800_000_000

    async def hmget(self, key, *fields):
        value = self.values.get(key, {})
        return [value.get(field) for field in fields]

    async def eval(self, script, key_count, *args):
        if "redis.call('TIME')" in script:
            rate_key, prefix, burst, per_second, budget, amount, reservation = args
            async with self.locks.setdefault(rate_key, asyncio.Lock()):
                bucket = self.values.setdefault(rate_key, {"tokens": float(burst), "time": 1_800_000_000})
                bucket["tokens"] = min(float(burst), bucket["tokens"] + 0.02 * float(per_second))
                if bucket["tokens"] < 1:
                    return "rate_limit", "2", ""
                day_key = prefix + str(self.now // 86400)
                usage = self.values.setdefault(day_key, {"used": 0, "reserved": 0})
                if usage["used"] + usage["reserved"] + int(amount) > int(budget):
                    return "budget_exhausted", "86400", ""
                bucket["tokens"] -= 1
                usage["reserved"] += int(amount)
                usage["r:" + reservation] = int(amount)
                return "ok", "0", day_key
        key, reservation, actual = args
        usage = self.values[key]
        reserved = usage.pop("r:" + reservation, None)
        if reserved is None:
            return 0
        usage["reserved"] -= int(reserved)
        usage["used"] += int(actual)
        return 1


@dataclass
class DemoTeam:
    id: str = "studio"
    burst: int = 2
    per_minute: int = 60
    budget: int = 20


def test_budget_reservations_are_atomic_and_settle_actual_usage():
    redis = MemoryRedis()
    quota = Quota(redis)
    team = DemoTeam()
    async def run_reservations():
        return await asyncio.gather(*(quota.reserve(team, 12) for _ in range(8)))
    results = asyncio.run(run_reservations())
    admitted = [item for item in results if item[0] not in {"rate_limit", "budget_exhausted"}]
    assert len(admitted) == 1
    key, _, reservation = admitted[0]
    asyncio.run(quota.settle(key, reservation, 7))
    assert redis.values[key]["reserved"] == 0
    assert redis.values[key]["used"] == 7
    redis.now += 86400
    used, reserved, _ = asyncio.run(quota.status(team, redis.now))
    assert used == reserved == 0


def test_reservations_cannot_cross_team_budget_boundary():
    redis = MemoryRedis()
    quota = Quota(redis)
    small_team = SimpleNamespace(id="research", burst=8, per_minute=60, budget=20)
    async def reserve_twice():
        return await quota.reserve(small_team, 16), await quota.reserve(small_team, 8)
    accepted, rejected = asyncio.run(reserve_twice())
    assert accepted[0] not in {"rate_limit", "budget_exhausted"}
    assert rejected[0] == "budget_exhausted"
    assert int(rejected[1]) > 0
