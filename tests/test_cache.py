import json

from app.services.cache import cache_key, get_cached_json, set_cached_json


class FakeRedis:
    def __init__(self):
        self.values = {}

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ex):
        self.values[key] = value
        self.ttl = ex

    async def delete(self, key):
        self.values.pop(key, None)


def test_cache_keys_are_stable_and_tenant_scoped():
    assert cache_key("search", "owner-a", "query") == cache_key(
        "search", "owner-a", "query"
    )
    assert cache_key("search", "owner-a", "query") != cache_key(
        "search", "owner-b", "query"
    )


async def test_json_cache_round_trip():
    redis = FakeRedis()
    await set_cached_json(redis, "search", "key", [{"score": 0.9}], 60)
    assert redis.ttl == 60
    assert json.loads(redis.values["key"]) == [{"score": 0.9}]
    assert await get_cached_json(redis, "search", "key") == [{"score": 0.9}]

