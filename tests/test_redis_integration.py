import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from redis.asyncio import Redis

from gateway.quota import Quota
from gateway.providers import ProviderError, route
from tests.conftest import REDIS_URL, PREFIX


async def reserve(quota, team, amount):
    return await quota.reserve(team, amount)


def team(team_id="it-studio", *, burst=8, rpm=600, budget=10_000):
    return SimpleNamespace(id=team_id, burst=burst, per_minute=rpm, budget=budget)


def test_atomic_concurrent_reservation_with_real_redis(clean_test_keys):
    demo_team = team("llm-routing-control-plane:integration:atomic", burst=32, budget=1000)
    async def run():
        client = Redis.from_url(REDIS_URL, decode_responses=True)
        quota = Quota(client)
        try:
            results = await asyncio.gather(*(reserve(quota, demo_team, 600) for _ in range(40)))
            admitted = [(key, reservation) for key, retry, reservation in results if key not in {"rate_limit", "budget_exhausted"}]
            assert len(admitted) == 1
            key, reservation = admitted[0]
            now, _ = await client.time()
            assert int(await client.hget(f"nx:budget:{demo_team.id}:{int(now) // 86400}", "reserved")) == 600
            await quota.settle(key, reservation, 22)
            await quota.settle(key, reservation, 99)
            assert await client.hget(key, "reserved") == "0"
            assert await client.hget(key, "used") == "22"
        finally:
            await client.aclose()
    asyncio.run(run())


def test_unknown_usage_keeps_conservative_reservation_in_real_redis(clean_test_keys):
    demo_team = team("llm-routing-control-plane:integration:unknown-usage", budget=2000)
    async def run():
        client = Redis.from_url(REDIS_URL, decode_responses=True)
        quota = Quota(client)
        try:
            key, _, reservation = await quota.reserve(demo_team, 1200)
            assert key not in {"rate_limit", "budget_exhausted"}
            # An uncertain upstream outcome intentionally does not call settle().
            now, _ = await client.time()
            used, reserved, _ = await quota.status(demo_team, now)
            assert (used, reserved) == (0, 1200)
        finally:
            await client.aclose()
    asyncio.run(run())


def test_rate_limit_refill_and_budget_rejection(clean_test_keys):
    demo_team = team("llm-routing-control-plane:integration:rate", burst=1, rpm=6000, budget=5000)
    poor = team("llm-routing-control-plane:integration:budget", burst=8, budget=500)
    async def run():
        client = Redis.from_url(REDIS_URL, decode_responses=True)
        quota = Quota(client)
        try:
            first = await quota.reserve(demo_team, 500)
            assert first[0] not in {"rate_limit", "budget_exhausted"}
            blocked = await quota.reserve(demo_team, 500)
            assert blocked[0] == "rate_limit"
            assert int(blocked[1]) >= 0
            await asyncio.sleep(0.025)
            refilled = await quota.reserve(demo_team, 500)
            assert refilled[0] not in {"rate_limit", "budget_exhausted"}
            over = await quota.reserve(poor, 501)
            assert over[0] == "budget_exhausted"
        finally:
            await client.aclose()
    asyncio.run(run())


def test_team_isolation_and_utc_rollover(clean_test_keys):
    studio = team("llm-routing-control-plane:integration:studio", budget=1000)
    research = team("llm-routing-control-plane:integration:research", budget=1000)
    async def run():
        client = Redis.from_url(REDIS_URL, decode_responses=True)
        quota = Quota(client)
        try:
            studio_key, _, studio_reservation = await quota.reserve(studio, 200)
            research_key, _, research_reservation = await quota.reserve(research, 300)
            assert studio_key.startswith(f"nx:budget:{studio.id}:")
            assert research_key.startswith(f"nx:budget:{research.id}:")
            assert studio_key != research_key
            await quota.settle(studio_key, studio_reservation, 50)
            await quota.settle(research_key, research_reservation, 70)
            now, _ = await client.time()
            studio_used, _, _ = await quota.status(studio, now)
            research_used, _, _ = await quota.status(research, now)
            assert (studio_used, research_used) == (50, 70)
            studio_tomorrow, _, _ = await quota.status(studio, now + 86400)
            assert studio_tomorrow == 0
        finally:
            await client.aclose()
    asyncio.run(run())


def test_redis_script_persistence_across_container_restart_marker(clean_test_keys):
    marker = "nx:llm-routing-control-plane:integration:persist-marker"
    clean_test_keys.set(marker, "before-restart", ex=3600)
    assert clean_test_keys.get(marker) == "before-restart"


def test_live_simulated_fallbacks_and_error_routes(live_gateway):
    httpx, key = live_gateway
    common = {"model": "llama3.2:1b", "team": "studio", "messages": [{"role": "user", "content": "Reply with one word: recovered."}], "max_tokens": 8}
    for failure, expected in [("429", "http_429"), ("503", "http_503"), ("timeout", "timeout")]:
        response = httpx.post("http://127.0.0.1:28000/api/demo/chat", json={**common, "failure": failure}, timeout=60)
        assert response.status_code == 200
        assert response.headers["x-gateway-provider"] == "ollama"
        assert len(response.headers.get("x-trace-id", "")) == 32
        assert response.json()["choices"][0]["message"]["content"]
        history = httpx.get("http://127.0.0.1:28000/api/demo/dashboard").json()["history"]
        event = next(item for item in history if item["id"] == response.headers["x-request-id"])
        assert event["attempts"][0]["error"] == expected
        assert event["attempts"][0]["simulated"] is True
        assert event["attempts"][1]["provider"] == "ollama"
        assert len(event["trace_id"]) == 32
        trace_response = None
        for _ in range(60):
            trace_response = httpx.get(f"http://127.0.0.1:28005/api/traces/{event['trace_id']}", timeout=5)
            if trace_response.status_code == 200:
                break
            time.sleep(0.25)
        assert trace_response is not None
        assert trace_response.status_code == 200
        trace_json = trace_response.json()
        assert "reply with one word: recovered" not in json.dumps(trace_json).lower()
        assert key not in json.dumps(trace_json)
        spans = [span for batch in trace_json["batches"] for scope in batch["scopeSpans"] for span in scope["spans"]]
        names = {span["name"] for span in spans}
        assert "routing.route" in names
        assert "provider.mock" in names
        assert "provider.ollama" in names
        assert "POST" in names
        assert "EVAL" in names


def test_invalid_api_key_and_real_ollama_completion(live_gateway):
    httpx, key = live_gateway
    bad = httpx.get("http://127.0.0.1:28000/v1/models", headers={"Authorization": "Bearer invalid-invalid-invalid-invalid"})
    assert bad.status_code == 401
    response = httpx.post("http://127.0.0.1:28000/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, json={"model": "llama3.2:1b", "messages": [{"role": "user", "content": "Reply with one word: hello."}], "max_tokens": 8}, timeout=60)
    assert response.status_code == 200
    assert response.headers.get("x-gateway-provider") == "ollama"
    assert len(response.headers.get("x-trace-id", "")) == 32
    assert response.json()["usage"]["total_tokens"] > 0


def test_live_observability_uses_prometheus_counts_and_histogram_percentiles(live_gateway):
    httpx, key = live_gateway
    base = "http://127.0.0.1:28000"
    response = httpx.post(
        f"{base}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
        json={"model": "llama3.2:1b", "messages": [{"role": "user", "content": "Reply with one word: metrics."}], "max_tokens": 8},
        timeout=60,
    )
    assert response.status_code == 200
    time.sleep(6)  # Prometheus scrape interval is five seconds.
    metrics = httpx.get(f"{base}/api/demo/observability", params={"window": "5m"}).json()
    assert metrics["available"] is True
    assert metrics["source"] == "live Prometheus scrape of LLM Routing Control Plane gateway"
    golden = metrics["golden_signals"]
    assert golden["requests_in_window"] >= 1
    assert golden["latency_p50_ms"] is not None
    assert golden["latency_p50_ms"] <= golden["latency_p95_ms"] <= golden["latency_p99_ms"]
    ollama = next(provider for provider in metrics["providers"] if provider["provider"] == "ollama")
    assert ollama["attempts"] >= 1
    assert ollama["availability"] == 1
    histogram_count = sum(bucket["value"] for bucket in metrics["distributions"]["latency_buckets"])
    prom_histogram = httpx.get(
        "http://127.0.0.1:28002/api/v1/query",
        params={"query": "sum(increase(routing_request_seconds_count[5m]))"},
    ).json()
    raw_histogram_count = float(prom_histogram["data"]["result"][0]["value"][1])
    assert abs(histogram_count - raw_histogram_count) < 0.05
    assert metrics["capacity"]["active_global"] == 0
    assert metrics["capacity"]["active_by_team"]["studio"] == 0

    prom = httpx.get("http://127.0.0.1:28002/api/v1/query", params={"query": "sum(increase(routing_requests_total[5m]))"}).json()
    raw_count = float(prom["data"]["result"][0]["value"][1])
    assert abs(raw_count - golden["requests_in_window"]) < 0.05
    assert metrics["process"]["cpu_cores"] is not None
    assert metrics["process"]["memory_bytes"] is not None
    assert metrics["process"]["uptime_seconds"] is not None


def test_oversized_request_is_rejected_before_json_parsing(live_gateway):
    httpx, key = live_gateway
    response = httpx.post(
        "http://127.0.0.1:28000/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        content=b"x" * 20_000,
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    assert response.headers.get("x-trace-id")


def test_api_contract_auth_validation_and_streamed_body_limit(live_gateway):
    httpx, key = live_gateway
    base = "http://127.0.0.1:28000"
    missing = httpx.get(f"{base}/v1/models")
    assert missing.status_code == 401
    assert missing.headers.get("x-request-id")
    unsupported = httpx.post(
        f"{base}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
        json={"model": "missing-model", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert unsupported.status_code == 404
    malformed = httpx.post(
        f"{base}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
        json={"model": "llama3.2:1b", "messages": []},
    )
    assert malformed.status_code == 400
    oversized_prompt = httpx.post(
        f"{base}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
        json={"model": "llama3.2:1b", "messages": [{"role": "user", "content": "x" * 4096}, {"role": "user", "content": "x"}], "max_tokens": 8},
    )
    assert oversized_prompt.status_code == 400
    excessive_output = httpx.post(
        f"{base}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
        json={"model": "llama3.2:1b", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 513},
    )
    assert excessive_output.status_code == 400
    stream = httpx.post(
        f"{base}/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        content=iter([b"x" * 9000, b"y" * 9000]),
    )
    assert stream.status_code == 413
    assert stream.json()["error"]["code"] == "request_too_large"
    assert stream.headers.get("x-trace-id")


def test_mock_only_overload_and_reliability_labs(live_gateway):
    httpx, _ = live_gateway
    base = "http://127.0.0.1:28000"
    overload = httpx.post(f"{base}/api/demo/labs/overload", json={"requests": 12, "concurrency": 6})
    assert overload.status_code == 200
    result = overload.json()
    assert result["sample_size"] == 12
    assert result["simulation"].startswith("bounded in-process mock workload")
    assert result["protected"]["max_active"] <= 4
    assert result["protected"]["rejected"] > 0
    assert result["protected"]["recovery_probe_admitted"] is True
    assert result["unprotected"]["recovery_probe_admitted"] is True
    assert result["unprotected"]["completed"] == 12
    assert result["unprotected"]["rejected"] == 0
    assert result["gateway_capacity"]["active"] == 0
    status = httpx.get(f"{base}/api/demo/labs/status").json()
    assert status["global_capacity"] == 32 and status["per_team_capacity"] == 8
    assert status["active"] == 0

    reliability = httpx.post(f"{base}/api/demo/labs/reliability", json={"samples": 2, "failure": "503"})
    assert reliability.status_code == 200
    data = reliability.json()
    assert data["simulation"].startswith("mock providers only")
    assert data["fallback_enabled"]["successes"] == 2
    assert data["fallback_enabled"]["recoveries"] == 2
    assert data["fallback_disabled"]["failures"] == 2
    assert data["fallback_disabled"]["successes"] == 0
    metrics = httpx.get(f"{base}/metrics").text
    assert "routing_inflight_chats 0.0" in metrics
    assert 'routing_lab_rejections_total{mode="protected",reason="concurrency"}' in metrics
    assert 'routing_rejections_total{reason="payload"}' in metrics

    trace_response = None
    for _ in range(60):
        trace_response = httpx.get(f"{base}/api/demo/traces/{data['trace_id']}", timeout=5)
        if trace_response.status_code == 200:
            break
        time.sleep(0.25)
    assert trace_response is not None and trace_response.status_code == 200
    assert trace_response.json()["spans"]
    assert "tempo_url" in trace_response.json()


def test_all_provider_failure_and_overall_deadline():
    class Offline:
        name = "offline"
        simulated = False
        timeout = 0.02
        async def complete(self, messages, max_tokens):
            raise ProviderError("connection_error")

    class Slow:
        name = "slow"
        simulated = True
        timeout = 5
        async def complete(self, messages, max_tokens):
            await asyncio.sleep(1)

    async def run():
        first_attempts = []
        first = await route([Offline(), Offline()], [], 8, first_attempts, time.monotonic() + 1)
        deadline_attempts = []
        start = time.monotonic()
        second = await route([Slow()], [], 8, deadline_attempts, start + 0.04)
        return first, first_attempts, second, deadline_attempts, time.monotonic() - start

    first, failures, second, deadline, duration = asyncio.run(run())
    assert first == (None, None)
    assert [attempt["error"] for attempt in failures] == ["connection_error", "connection_error"]
    assert second == (None, None)
    assert deadline[0]["error"] == "timeout"
    assert duration < 0.15
