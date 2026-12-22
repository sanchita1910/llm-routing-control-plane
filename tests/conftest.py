import os
from pathlib import Path

import pytest
import redis
from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
ENV = dotenv_values(ROOT / ".env")
REDIS_URL = ENV.get("REDIS_URL", "redis://127.0.0.1:28003/0")
PREFIX = "llm-routing-control-plane:integration:"
REDIS_TEST_PATTERN = "nx:*llm-routing-control-plane:integration:*"


@pytest.fixture(scope="session")
def real_redis():
    client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    client.ping()
    yield client
    client.close()


@pytest.fixture(scope="function")
def clean_test_keys(real_redis):
    for key in real_redis.scan_iter(REDIS_TEST_PATTERN):
        real_redis.delete(key)
    yield real_redis
    for key in real_redis.scan_iter(REDIS_TEST_PATTERN):
        real_redis.delete(key)


@pytest.fixture(scope="session")
def live_gateway():
    import httpx

    key = ENV.get("STUDIO_API_KEY")
    if not key:
        pytest.skip("Run gateway.setup to create local API keys")
    try:
        response = httpx.get("http://127.0.0.1:28000/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=1)
    except httpx.HTTPError:
        pytest.skip("Start the local LLM Routing Control Plane gateway on port 28000")
    assert response.status_code == 200
    yield httpx, key


def test_redis_service_is_available(real_redis):
    assert real_redis.ping()
