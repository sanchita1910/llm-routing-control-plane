import json
import logging
import os
import asyncio
import math
import resource
import subprocess
from contextlib import asynccontextmanager
from dataclasses import dataclass
from hmac import compare_digest
from pathlib import Path
from time import monotonic, time
from typing import Literal
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field, model_validator
from redis.asyncio import Redis
from redis.exceptions import RedisError
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from .providers import Completion, MockFailure, Ollama, route
from .quota import Quota
from .observability import read_observability

load_dotenv()
TRACING_ENABLED = os.getenv("OTEL_ENABLED", "1").lower() not in {"0", "false", "no"}
LOG = logging.getLogger("uvicorn.error")
REQUESTS = Counter("routing_requests", "Chat requests", ["status"])
LATENCY = Histogram("routing_request_seconds", "Gateway duration")
GATEWAY_OVERHEAD = Histogram("routing_gateway_overhead_seconds", "Gateway time excluding upstream provider attempts")
ATTEMPTS = Counter("routing_provider_attempts", "Provider attempts", ["provider", "result"])
PROVIDER_LATENCY = Histogram("routing_provider_seconds", "Provider attempt duration", ["provider"])
FALLBACKS = Counter("routing_fallbacks", "Requests attempting an alternate provider")
RECOVERIES = Counter("routing_fallback_recoveries", "Requests successfully completed after a provider failure")
PROMPT_TOKENS = Counter("routing_prompt_tokens", "Prompt tokens reported by successful providers", ["provider"])
COMPLETION_TOKENS = Counter("routing_completion_tokens", "Completion tokens reported by successful providers", ["provider"])
MODEL_LOAD = Histogram("routing_ollama_model_load_seconds", "Ollama model load duration reported by the provider")
PROMPT_EVAL = Histogram("routing_ollama_prompt_eval_seconds", "Ollama prompt evaluation duration reported by the provider")
GENERATION = Histogram("routing_ollama_generation_seconds", "Ollama generation duration reported by the provider")
QUOTA_OPERATION = Histogram("routing_quota_operation_seconds", "Redis quota operation duration", ["operation"])
PROCESS_CPU = Gauge("routing_gateway_process_cpu_seconds", "Cumulative process CPU time sampled at the metrics endpoint")
PROCESS_MEMORY = Gauge("routing_gateway_process_resident_memory_bytes", "Current resident process memory sampled by ps")
PROCESS_UPTIME = Gauge("routing_gateway_process_uptime_seconds", "Gateway process uptime")
REJECTIONS = Counter("routing_quota_rejections", "Quota rejections", ["reason"])
REJECTION_TOTAL = Counter("routing_rejections_total", "Application request rejections", ["reason"])
INFLIGHT = Gauge("routing_inflight_chats", "Currently admitted chat work")
LAB_REQUESTS = Counter("routing_lab_requests_total", "Bounded mock-only experiment requests", ["experiment", "outcome"])
LAB_REJECTIONS = Counter("routing_lab_rejections_total", "Mock-only overload experiment rejections", ["reason", "mode"])
LAB_ACTIVE = Gauge("routing_lab_active_requests", "Active mock-only workload operations", ["mode"])
LATENCY_BUCKETS = (100, 300, 1000, 3000, 10000)
DEADLINE_SECONDS = 30
MAX_REQUEST_BYTES = 16 * 1024
MAX_INFLIGHT_CHATS = 32
MAX_TEAM_INFLIGHT_CHATS = 8
REJECTION_COUNTS = {}
PROCESS_STARTED = monotonic()
TRACE_CUSTOM_ATTRIBUTE_SUFFIXES = frozenset({
    "auth.outcome", "experiment.concurrency", "experiment.failure", "experiment.failures",
    "experiment.fallback_enabled", "experiment.protected_rejections", "experiment.samples",
    "experiment.successes", "fallback", "model", "overload.index", "overload.mode",
    "provider", "provider.error", "provider.outcome", "quota.outcome", "rejection.reason",
    "request_id", "simulated", "simulated_failure", "team", "usage.known",
})
TRACE_CUSTOM_SPAN_SUFFIXES = frozenset({
    "experiment.overload", "experiment.reliability", "experiment.reliability.comparison",
    "overload.request", "quota.reserve", "quota.settle", "rejection.payload", "route",
})
for _status in (200, 400, 401, 404, 413, 429, 503, 504):
    REQUESTS.labels(_status)
for _reason in (
    "payload", "local_access_only", "invalid_api_key", "unsupported_model",
    "rate_limit", "budget_exhausted", "team_concurrency", "global_concurrency",
    "lab_concurrency", "lab_deadline",
):
    REJECTION_TOTAL.labels(_reason)
for _provider in ("ollama", "mock", "mock_recovery"):
    PROMPT_TOKENS.labels(_provider)
    COMPLETION_TOKENS.labels(_provider)
    for _result in ("success", "http_429", "http_503", "timeout", "connection_error", "transport_error", "invalid_response", "http_400"):
        ATTEMPTS.labels(_provider, _result)
    PROVIDER_LATENCY.labels(_provider)


def observe_chat_request(status, elapsed_seconds, provider_seconds=0):
    REQUESTS.labels(status).inc()
    LATENCY.observe(elapsed_seconds)
    GATEWAY_OVERHEAD.observe(max(0, elapsed_seconds - provider_seconds))


class ConcurrencyGate:
    def __init__(self, global_limit, per_team_limit, metrics=True):
        self.global_limit = global_limit
        self.per_team_limit = per_team_limit
        self.active = 0
        self.by_team = {}
        self.lock = asyncio.Lock()
        self.metrics = metrics

    async def acquire(self, team_id):
        async with self.lock:
            team_active = self.by_team.get(team_id, 0)
            if self.active >= self.global_limit or team_active >= self.per_team_limit:
                return False
            self.active += 1
            self.by_team[team_id] = team_active + 1
            if self.metrics:
                INFLIGHT.inc()
            return True

    async def release(self, team_id):
        async with self.lock:
            if self.by_team.get(team_id, 0) <= 0:
                raise RuntimeError("Concurrency gate release without a matching admission")
            self.active -= 1
            remaining = self.by_team[team_id] - 1
            if remaining:
                self.by_team[team_id] = remaining
            else:
                del self.by_team[team_id]
            if self.metrics:
                INFLIGHT.dec()


CHAT_GATE = ConcurrencyGate(MAX_INFLIGHT_CHATS, MAX_TEAM_INFLIGHT_CHATS)
LAB_GATE = ConcurrencyGate(global_limit=2, per_team_limit=2, metrics=False)


def mark_rejection(reason, *, simulated=False):
    if reason in {"rate_limit", "budget_exhausted"}:
        REJECTIONS.labels(reason).inc()
    REJECTION_TOTAL.labels(reason).inc()
    REJECTION_COUNTS[reason] = REJECTION_COUNTS.get(reason, 0) + 1
    span = trace.get_current_span()
    if span.get_span_context().is_valid:
        span.set_status(Status(StatusCode.ERROR, reason))
        span.set_attribute("routing.rejection.reason", reason)
        span.set_attribute("routing.simulated", simulated)
        span.add_event("routing.request.rejected", {"reason": reason, "simulated": simulated})


async def try_acquire_chat_slot(team_id):
    return await CHAT_GATE.acquire(team_id)


async def release_chat_slot(team_id):
    await CHAT_GATE.release(team_id)


@dataclass(frozen=True)
class Team:
    id: str
    name: str
    key: str
    budget: int
    burst: int
    per_minute: int


def load_team(team_id, name, budget, burst, rpm):
    prefix = team_id.upper()
    key = os.environ.get(f"{prefix}_API_KEY", "")
    values = (
        int(os.environ.get(f"{prefix}_BUDGET", budget)),
        int(os.environ.get(f"{prefix}_BURST", burst)),
        int(os.environ.get(f"{prefix}_PER_MINUTE", rpm)),
    )
    if not key.isascii() or len(key) < 24 or min(values) <= 0:
        raise RuntimeError(f"Invalid {prefix} settings. Run python -m gateway.setup first.")
    return Team(team_id, name, key, *values)


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=4096)


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str
    messages: list[Message] = Field(min_length=1, max_length=16)
    max_tokens: int = Field(default=128, ge=1, le=512)
    stream: Literal[False] = False

    @model_validator(mode="after")
    def validate_messages(self):
        if sum(len(message.content.encode()) for message in self.messages) > 4096:
            raise ValueError("Messages exceed 4096 UTF-8 bytes")
        return self


class DemoChat(Chat):
    team: str
    failure: Literal["429", "503", "timeout"] | None = None


class OverloadExperiment(BaseModel):
    requests: int = Field(default=24, ge=1, le=48)
    concurrency: int = Field(default=12, ge=1, le=12)


class ReliabilityExperiment(BaseModel):
    samples: int = Field(default=5, ge=1, le=20)
    failure: Literal["429", "503", "timeout"] = "503"


class RequestSizeLimitMiddleware:
    """Bound streamed request bodies, including requests without Content-Length."""
    def __init__(self, app, limit):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = monotonic()
        track_chat = scope.get("path") == "/v1/chat/completions"
        length = headers.get(b"content-length")
        if length:
            try:
                if int(length) > self.limit:
                    with trace.get_tracer("routing.rejections").start_as_current_span("routing.rejection.payload") as span:
                        span.set_attribute("routing.rejection.reason", "payload")
                        span.set_attribute("routing.request_id", request_id)
                        mark_rejection("payload")
                        trace_id = f"{span.get_span_context().trace_id:032x}"
                        await JSONResponse(
                            {"error": {"message": "Request body exceeds 16 KiB.", "type": "invalid_request_error", "param": None, "code": "request_too_large"}},
                            status_code=413, headers={"X-Request-ID": request_id, "X-Trace-ID": trace_id},
                        )(scope, receive, send)
                    if track_chat:
                        observe_chat_request(413, monotonic() - started)
                    return
            except ValueError:
                await JSONResponse({"error": {"message": "Invalid Content-Length.", "type": "invalid_request_error", "param": None, "code": "invalid_content_length"}}, status_code=400)(scope, receive, send)
                if track_chat:
                    observe_chat_request(400, monotonic() - started)
                return
        size = 0
        oversized = False

        async def bounded_receive():
            nonlocal size, oversized
            message = await receive()
            if message["type"] == "http.request":
                size += len(message.get("body", b""))
                if size > self.limit:
                    oversized = True
                    scope["state"]["request_too_large"] = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message):
            if not oversized:
                await send(message)

        try:
            await self.app(scope, bounded_receive, guarded_send)
        except Exception:
            if not oversized:
                raise
        if oversized:
            with trace.get_tracer("routing.rejections").start_as_current_span("routing.rejection.payload") as span:
                span.set_attribute("routing.rejection.reason", "payload")
                span.set_attribute("routing.request_id", request_id)
                mark_rejection("payload")
                trace_id = f"{span.get_span_context().trace_id:032x}"
                await JSONResponse(
                    {"error": {"message": "Request body exceeds 16 KiB.", "type": "invalid_request_error", "param": None, "code": "request_too_large"}},
                    status_code=413, headers={"X-Request-ID": request_id, "X-Trace-ID": trace_id},
                )(scope, receive, send)
            if track_chat:
                observe_chat_request(413, monotonic() - started)


class MockRecovery:
    name = "mock_recovery"
    simulated = True
    timeout = 0.05

    async def complete(self, messages, max_tokens):
        await asyncio.sleep(0.01)
        return Completion("simulated recovery", 1, 1)


def percentile(values, quantile):
    return round(sorted(values)[min(len(values) - 1, max(0, math.ceil(len(values) * quantile) - 1))], 2) if values else None


@asynccontextmanager
async def lifespan(app):
    teams = [load_team("studio", "Studio", 30000, 8, 30), load_team("research", "Research", 2400, 2, 6)]
    if teams[0].key == teams[1].key:
        raise RuntimeError("Team API keys must be distinct")
    provider = None
    if TRACING_ENABLED:
        resource = Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "llm-routing-control-plane-gateway")})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(
            endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:28004"), insecure=True,
        )))
        trace.set_tracer_provider(provider)
        HTTPXClientInstrumentor().instrument()
        RedisInstrumentor().instrument()
    async with (
        Redis.from_url(
            os.getenv("REDIS_URL", "redis://127.0.0.1:28003/0"), decode_responses=True,
            socket_timeout=0.75, socket_connect_timeout=0.75,
        ) as redis,
        httpx.AsyncClient(base_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"), timeout=None) as client,
        httpx.AsyncClient(timeout=httpx.Timeout(2.5, connect=0.5)) as prometheus_client,
        httpx.AsyncClient(timeout=httpx.Timeout(1.5, connect=0.5)) as tempo_client,
    ):
        app.state.teams = {team.id: team for team in teams}
        app.state.redis = redis
        app.state.quota = Quota(redis)
        app.state.ollama = Ollama(client, os.getenv("OLLAMA_MODEL", "llama3.2:1b"))
        app.state.demo = os.getenv("GATEWAY_DEMO", "0") == "1"
        app.state.gateway_port = int(os.getenv("GATEWAY_PORT", "28000"))
        app.state.tracer = trace.get_tracer("llm-routing-control-plane.gateway")
        app.state.prometheus_client = prometheus_client
        app.state.tempo_client = tempo_client
        app.state.tracing_enabled = TRACING_ENABLED
        app.state.max_inflight_chats = MAX_INFLIGHT_CHATS
        app.state.max_team_inflight_chats = MAX_TEAM_INFLIGHT_CHATS
        app.state.chat_gate = CHAT_GATE
        yield
    if provider:
        provider.force_flush(timeout_millis=3000)
        provider.shutdown()


app = FastAPI(title="LLM Routing Control Plane", lifespan=lifespan)
app.add_middleware(RequestSizeLimitMiddleware, limit=MAX_REQUEST_BYTES)
if TRACING_ENABLED:
    FastAPIInstrumentor.instrument_app(app)


@app.middleware("http")
async def local_requests(request, call_next):
    started = monotonic()
    request.state.request_id = getattr(request.state, "request_id", uuid4().hex)
    host = request.url.hostname
    origin = request.headers.get("origin")
    # Host and same-origin checks also protect the loopback demo from external browser pages.
    is_metrics = request.url.path == "/metrics" and request.method == "GET"
    if not is_metrics and (
        host not in {"127.0.0.1", "localhost", "::1"}
        or (origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}")
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        response = error_response(403, "local_access_only", "Use the local LLM Routing Control Plane origin.")
        mark_rejection("local_access_only")
    else:
        response = await call_next(request)
    if request.url.path == "/v1/chat/completions" and not getattr(request.state, "request_too_large", False):
        observe_chat_request(
            response.status_code, monotonic() - started,
            getattr(request.state, "provider_duration_seconds", 0),
        )
    response.headers["X-Request-ID"] = request.state.request_id
    span_context = trace.get_current_span().get_span_context()
    if span_context.is_valid:
        response.headers["X-Trace-ID"] = f"{span_context.trace_id:032x}"
    return response


def error_response(status, code, message, headers=None):
    return JSONResponse(
        {"error": {"message": message, "type": "server_error" if status >= 500 else "invalid_request_error",
                   "param": None, "code": code}},
        status, headers=headers,
    )


def correlate(request, response):
    response.headers["X-Request-ID"] = request.state.request_id
    span_context = trace.get_current_span().get_span_context()
    if span_context.is_valid:
        response.headers["X-Trace-ID"] = f"{span_context.trace_id:032x}"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    mark_rejection("payload")
    return correlate(request, error_response(400, "invalid_request", "Invalid chat payload. See /docs for the supported fields."))


@app.exception_handler(RedisError)
async def redis_error(request, exc):
    return correlate(request, error_response(503, "redis_unavailable", "Usage storage is unavailable. Try again shortly."))


def authenticate(request):
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    team = None
    if scheme.lower() == "bearer" and key.isascii():
        team = next((team for team in request.app.state.teams.values() if compare_digest(team.key, key)), None)
    span = trace.get_current_span()
    if span.get_span_context().is_valid:
        span.set_attribute("routing.auth.outcome", "accepted" if team else "rejected")
        if team:
            span.set_attribute("routing.team", team.id)
    if team is None:
        mark_rejection("invalid_api_key")
    return team


def model_list(state):
    return [{"id": state.ollama.model, "object": "model", "owned_by": "local"}]


@app.get("/v1/models")
async def models(request: Request):
    if authenticate(request) is None:
        return correlate(request, error_response(401, "invalid_api_key", "A valid team API key is required."))
    return {"object": "list", "data": model_list(request.app.state)}


async def record(redis, event):
    day = event["created"] // 86400
    keys = (f"nx:stats:{day}", f"nx:teamstats:{event['team']}:{day}")
    async with redis.pipeline(transaction=True) as pipe:
        pipe.lpush("nx:history", json.dumps(event))
        pipe.ltrim("nx:history", 0, 199)
        for key in keys:
            bucket = next((limit for limit in LATENCY_BUCKETS if event["latency_ms"] <= limit), "overflow")
            for field, amount in (
                ("total", 1), ("success", int(event["status"] == 200)),
                ("fallbacks", int(event["fallback"])),
                ("latency_ms", round(event["latency_ms"])),
                (f"status:{event['status']}", 1), (f"latency:{bucket}", 1),
            ):
                pipe.hincrby(key, field, amount)
            if event["error"]:
                pipe.hincrby(key, f"error:{event['error']}", 1)
            pipe.expireat(key, (day + 2) * 86400)
        await pipe.execute()


async def process_chat(request, body, team, failure=None):
    state = request.app.state
    start = monotonic()
    created = int(time())
    request_id = request.state.request_id
    request_span = trace.get_current_span()
    if request_span.get_span_context().is_valid:
        request_span.set_attribute("routing.request_id", request_id)
    attempts = []
    provider = result = code = None
    response = None

    try:
        if team is None:
            code = "invalid_api_key"
            response = error_response(401, code, "A valid team API key is required.")
        elif body.model != state.ollama.model:
            code = "model_not_found"
            mark_rejection("unsupported_model")
            response = error_response(404, code, "Select a model listed at /v1/models.")
        else:
            with state.tracer.start_as_current_span("routing.quota.reserve") as quota_span:
                quota_span.set_attribute("routing.team", team.id)
                quota_started = monotonic()
                try:
                    admission, retry, reservation = await state.quota.reserve(
                        team, state.ollama.context + body.max_tokens,
                    )
                finally:
                    QUOTA_OPERATION.labels("reserve").observe(monotonic() - quota_started)
                quota_span.set_attribute("routing.quota.outcome", admission if admission in {"rate_limit", "budget_exhausted"} else "reserved")
            if admission in {"rate_limit", "budget_exhausted"}:
                code = admission
                mark_rejection(code)
                message = "Team request rate exceeded." if code == "rate_limit" else "Team daily token budget exceeded."
                response = error_response(429, code, message, {"Retry-After": str(retry)})
            else:
                key = admission
                providers = [MockFailure(failure), state.ollama] if failure else [state.ollama]
                deadline = start + DEADLINE_SECONDS
                with state.tracer.start_as_current_span("routing.route") as route_span:
                    route_span.set_attribute("routing.team", team.id)
                    route_span.set_attribute("routing.model", body.model)
                    route_span.set_attribute("routing.simulated_failure", failure or "none")
                    route_span.set_attribute("routing.request_id", request_id)
                    provider, result = await route(
                        providers, [message.model_dump() for message in body.messages],
                        body.max_tokens, attempts, deadline,
                    )
                    route_span.set_attribute("routing.fallback", len(attempts) > 1)
                    route_span.set_attribute("routing.provider", provider or "none")
                    if result is None:
                        route_span.set_status(Status(StatusCode.ERROR, "providers_unavailable"))
                uncertain = any(attempt.get("uncertain") for attempt in attempts)
                if not uncertain:
                    with state.tracer.start_as_current_span("routing.quota.settle") as quota_span:
                        quota_span.set_attribute("routing.team", team.id)
                        quota_span.set_attribute("routing.usage.known", result is not None)
                        quota_started = monotonic()
                        try:
                            await state.quota.settle(key, reservation, result.usage["total_tokens"] if result else 0)
                        finally:
                            QUOTA_OPERATION.labels("settle").observe(monotonic() - quota_started)
                if result:
                    response = JSONResponse({
                        "id": f"chatcmpl-{request_id}", "object": "chat.completion", "created": created,
                        "model": body.model, "choices": [{
                            "index": 0, "message": {"role": "assistant", "content": result.text},
                            "finish_reason": result.finish_reason,
                        }], "usage": result.usage,
                    }, headers={"X-Gateway-Provider": provider})
                else:
                    expired = monotonic() >= deadline
                    code = "deadline_exceeded" if expired else "providers_unavailable"
                    response = error_response(504 if expired else 503, code, "No provider completed the request.")
    except RedisError:
        code = "redis_unavailable"
        response = error_response(503, code, "Usage storage is unavailable. Try again shortly.")

    span_context = trace.get_current_span().get_span_context()
    trace_id = f"{span_context.trace_id:032x}" if span_context.is_valid else None
    event = {
        "id": request_id, "team": team.id if team else None, "created": created,
        "status": response.status_code, "error": code, "model": body.model,
        "latency_ms": round((monotonic() - start) * 1000, 1), "provider": provider,
        "fallback": len(attempts) > 1, "attempts": attempts, "usage": result.usage if result else None,
        "trace_id": trace_id,
    }
    if trace_id:
        response.headers["X-Trace-ID"] = trace_id
    if team is not None:
        try:
            await record(state.redis, event)
        except RedisError:
            LOG.warning("request history unavailable for %s", request_id)
    provider_seconds = sum(attempt["duration_ms"] for attempt in attempts) / 1000
    request.state.provider_duration_seconds = provider_seconds
    if event["fallback"]:
        FALLBACKS.inc()
        if result is not None:
            RECOVERIES.inc()
    for attempt in attempts:
        ATTEMPTS.labels(attempt["provider"], attempt["error"] or "success").inc()
        PROVIDER_LATENCY.labels(attempt["provider"]).observe(attempt["duration_ms"] / 1000)
    if result is not None:
        PROMPT_TOKENS.labels(provider).inc(result.prompt_tokens)
        COMPLETION_TOKENS.labels(provider).inc(result.completion_tokens)
        if provider == "ollama":
            if result.model_load_ms is not None:
                MODEL_LOAD.observe(result.model_load_ms / 1000)
            if result.prompt_eval_ms is not None:
                PROMPT_EVAL.observe(result.prompt_eval_ms / 1000)
            if result.generation_ms is not None:
                GENERATION.observe(result.generation_ms / 1000)
    LOG.info("%s", json.dumps({"event": "chat.completed", **event}))
    return response


@app.post("/v1/chat/completions")
async def completions(request: Request, body: Chat):
    team = authenticate(request)
    if team is None:
        return await process_chat(request, body, None)
    if await try_acquire_chat_slot(team.id):
        try:
            return await process_chat(request, body, team)
        finally:
            await release_chat_slot(team.id)
    reason = "team_concurrency" if CHAT_GATE.by_team.get(team.id, 0) >= MAX_TEAM_INFLIGHT_CHATS else "global_concurrency"
    mark_rejection(reason)
    return correlate(request, error_response(503, "gateway_overloaded", "Gateway is at its concurrent request limit. Retry shortly.", {"Retry-After": "1"}))


@app.get("/metrics", include_in_schema=False)
async def metrics():
    usage = resource.getrusage(resource.RUSAGE_SELF)
    PROCESS_CPU.set(usage.ru_utime + usage.ru_stime)
    PROCESS_UPTIME.set(monotonic() - PROCESS_STARTED)
    try:
        output = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(os.getpid())],
            capture_output=True, text=True, timeout=0.5, check=True,
        ).stdout.strip()
        if output.isdigit():
            PROCESS_MEMORY.set(int(output) * 1024)
    except (OSError, subprocess.SubprocessError):
        pass
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/api/demo/chat")
async def demo_chat(request: Request, body: DemoChat):
    state = request.app.state
    if not state.demo:
        return error_response(404, "demo_disabled", "Enable local demo mode to use this view.")
    team = state.teams.get(body.team)
    if team is None:
        return error_response(400, "unknown_team", "Select a configured demo team.")
    if await try_acquire_chat_slot(team.id):
        try:
            return await process_chat(request, body, team, body.failure)
        finally:
            await release_chat_slot(team.id)
    reason = "team_concurrency" if CHAT_GATE.by_team.get(team.id, 0) >= MAX_TEAM_INFLIGHT_CHATS else "global_concurrency"
    mark_rejection(reason)
    return correlate(request, error_response(503, "gateway_overloaded", "Gateway is at its concurrent request limit. Retry shortly.", {"Retry-After": "1"}))


@app.get("/api/demo/dashboard")
async def dashboard(request: Request):
    state = request.app.state
    if not state.demo:
        return error_response(404, "demo_disabled", "Enable local demo mode to use this view.")
    epoch, _ = await state.redis.time()
    day = epoch // 86400
    stats = await state.redis.hgetall(f"nx:stats:{day}")
    history = [json.loads(item) for item in await state.redis.lrange("nx:history", 0, 199)]
    teams = []
    for team in state.teams.values():
        used, reserved, reset = await state.quota.status(team, epoch)
        limits = await state.redis.hmget(f"nx:teamstats:{team.id}:{day}", "error:rate_limit", "error:budget_exhausted")
        teams.append({
            "id": team.id, "name": team.name, "key": f"nx_••••••{team.key[-4:]}",
            "budget": team.budget, "used": used, "reserved": reserved,
            "remaining": max(0, team.budget - used - reserved), "reset": reset,
            "burst": team.burst, "per_minute": team.per_minute,
            "rate_rejections": int(limits[0] or 0), "budget_rejections": int(limits[1] or 0),
        })
    total = int(stats.get("total", 0))
    return {
        "summary": {
            "total": total,
            "success_rate": int(stats.get("success", 0)) / total if total else None,
            "fallbacks": int(stats.get("fallbacks", 0)),
            "average_latency_ms": int(stats.get("latency_ms", 0)) / total if total else None,
            "distribution": {key.split(":")[1]: int(value) for key, value in stats.items() if key.startswith("status:")},
            "latency_buckets": [
                {"label": label, "count": int(stats.get(f"latency:{key}", 0))}
                for key, label in zip((*LATENCY_BUCKETS, "overflow"), (
                    "≤100 ms", "101–300 ms", "301 ms–1 s", "1–3 s", "3–10 s", ">10 s",
                ))
            ],
        },
        "providers": [
            {"name": "Ollama", "available": await state.ollama.health(), "simulated": False},
            {"name": "Mock provider", "available": True, "simulated": True},
        ],
        "teams": teams, "models": model_list(state), "history": history,
    }


def require_demo(request):
    if not request.app.state.demo:
        return error_response(404, "demo_disabled", "Enable local demo mode to use this view.")
    return None


@app.get("/api/demo/labs/status")
async def labs_status(request: Request):
    unavailable = require_demo(request)
    if unavailable:
        return unavailable
    return {
        "active": CHAT_GATE.active,
        "global_capacity": MAX_INFLIGHT_CHATS,
        "per_team_capacity": MAX_TEAM_INFLIGHT_CHATS,
        "rejections": dict(REJECTION_COUNTS),
        "tracing_enabled": TRACING_ENABLED,
        "source": "gateway process metrics",
    }


@app.get("/api/demo/observability")
async def observability(request: Request, window: Literal["5m", "15m", "1h", "6h", "24h"] = "15m"):
    unavailable = require_demo(request)
    if unavailable:
        return unavailable
    return await read_observability(request, window)


@app.get("/api/demo/traces/{query}")
async def trace_lookup(request: Request, query: str):
    unavailable = require_demo(request)
    if unavailable:
        return unavailable
    if len(query) != 32 or any(character not in "0123456789abcdefABCDEF" for character in query):
        return error_response(400, "invalid_trace_query", "Enter a 32-character request ID or trace ID.")
    history = await request.app.state.redis.lrange("nx:history", 0, 199)
    event = next((json.loads(item) for item in history if json.loads(item)["id"].lower() == query.lower()), None)
    trace_id = event.get("trace_id") if event else query.lower()
    if not trace_id:
        return error_response(404, "trace_not_found", "No retained trace is linked to this request ID.")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(2.5, connect=0.5)) as client:
            response = await client.get(f"http://127.0.0.1:28005/api/traces/{trace_id}")
        if response.status_code == 404:
            return error_response(404, "trace_not_ready", "Tempo has not stored this trace yet. Try again shortly.")
        response.raise_for_status()
        trace_data = response.json()
    except (httpx.HTTPError, ValueError):
        return error_response(503, "tempo_unavailable", "Tempo trace storage is unavailable.")
    spans = []
    for batch in trace_data.get("batches", []):
        resource_attributes = {
            item.get("key"): item.get("value", {}).get("stringValue")
            for item in batch.get("resource", {}).get("attributes", [])
            if item.get("key") == "service.name"
        }
        for scope in batch.get("scopeSpans", []):
            for span in scope.get("spans", []):
                attributes = {item.get("key"): next(iter(item.get("value", {}).values()), None) for item in span.get("attributes", [])}
                safe_keys = {"service.name", "http.method", "http.route", "http.status_code", "db.system", "db.operation.name"}
                safe_attributes = {key: value for key, value in attributes.items() if key in safe_keys}
                for key, value in attributes.items():
                    suffix = key.partition(".")[2]
                    if suffix in TRACE_CUSTOM_ATTRIBUTE_SUFFIXES:
                        safe_attributes[f"routing.{suffix}"] = value
                start_ns = int(span.get("startTimeUnixNano", 0))
                end_ns = int(span.get("endTimeUnixNano", 0))
                span_name = str(span.get("name", "unknown"))
                span_suffix = span_name.partition(".")[2]
                if span_suffix in TRACE_CUSTOM_SPAN_SUFFIXES:
                    span_name = f"routing.{span_suffix}"
                spans.append({
                    "name": span_name, "duration_ms": round(max(0, end_ns - start_ns) / 1_000_000, 2),
                    "start_ns": start_ns, "status": span.get("status", {}).get("code", "Unset"),
                    "attributes": {**resource_attributes, **safe_attributes},
                })
    spans.sort(key=lambda item: item["start_ns"])
    first = spans[0]["start_ns"] if spans else 0
    for span in spans:
        span["offset_ms"] = round((span["start_ns"] - first) / 1_000_000, 2)
        del span["start_ns"]
    tempo_query = {"schemaVersion": "1", "panes": json.dumps({
        "routing": {"datasource": "routing-tempo", "queries": [{"refId": "A", "queryType": "traceql", "query": f'{{ trace:id = "{trace_id}" }}'}], "range": {"from": "now-1h", "to": "now"}},
    }, separators=(",", ":")), "orgId": "1"}
    return {
        "request_id": event.get("id") if event else None,
        "trace_id": trace_id,
        "provider_outcome": event.get("error") or ("completed" if event and event["status"] == 200 else None) if event else None,
        "fallback": event.get("fallback") if event else None,
        "attempts": event.get("attempts", []) if event else [],
        "spans": spans,
        "tempo_url": f"http://127.0.0.1:28001/explore?{urlencode(tempo_query)}",
    }


async def run_overload_mode(sample_count, concurrency, protected, tracer):
    cap = min(4, concurrency) if protected else concurrency
    mode = "protected" if protected else "mock_unprotected"
    gate = ConcurrencyGate(cap, cap, metrics=False)
    admitted = completed = rejected = max_active = 0
    latencies = []
    rejections = {"concurrency": 0}

    async def one(index):
        nonlocal admitted, completed, rejected, max_active
        started = monotonic()
        LAB_REQUESTS.labels("overload", "incoming").inc()
        with tracer.start_as_current_span("routing.overload.request") as span:
            span.set_attribute("routing.simulated", True)
            span.set_attribute("routing.overload.mode", mode)
            span.set_attribute("routing.overload.index", index)
            if not await gate.acquire("mock"):
                rejected += 1
                rejections["concurrency"] += 1
                LAB_REQUESTS.labels("overload", "rejected").inc()
                LAB_REJECTIONS.labels("concurrency", mode).inc()
                span.set_attribute("routing.rejection.reason", "concurrency")
                span.add_event("routing.request.rejected", {"reason": "concurrency", "simulated": True})
                return
            admitted += 1
            max_active = max(max_active, gate.active)
            LAB_REQUESTS.labels("overload", "admitted").inc()
            LAB_ACTIVE.labels(mode).inc()
            try:
                await asyncio.sleep(0.012)
                completed += 1
                latencies.append((monotonic() - started) * 1000)
                LAB_REQUESTS.labels("overload", "completed").inc()
            finally:
                await gate.release("mock")
                LAB_ACTIVE.labels(mode).dec()

    for start in range(0, sample_count, concurrency):
        await asyncio.gather(*(one(index) for index in range(start, min(start + concurrency, sample_count))))
    recovery_start = monotonic()
    recovery_admitted = await gate.acquire("mock")
    if recovery_admitted:
        try:
            await asyncio.sleep(0.012)
        finally:
            await gate.release("mock")
    recovery_ms = (monotonic() - recovery_start) * 1000
    return {
        "mode": mode, "received": sample_count, "admitted": admitted,
        "completed": completed, "rejected": rejected,
        "rejection_categories": rejections, "capacity": cap,
        "max_active": max_active, "p50_ms": percentile(latencies, 0.50),
        "p95_ms": percentile(latencies, 0.95), "recovery_probe_admitted": recovery_admitted,
        "recovery_probe_ms": round(recovery_ms, 2),
        "latencies_ms": [round(value, 2) for value in latencies],
    }


@app.post("/api/demo/labs/overload")
async def overload_experiment(request: Request, body: OverloadExperiment):
    unavailable = require_demo(request)
    if unavailable:
        return unavailable
    if not await LAB_GATE.acquire("local-lab"):
        mark_rejection("lab_concurrency")
        return correlate(request, error_response(503, "lab_busy", "Another local experiment is running. Retry shortly.", {"Retry-After": "1"}))
    try:
        state = request.app.state
        start = monotonic()
        started_at = int(time())
        with state.tracer.start_as_current_span("routing.experiment.overload") as span:
            span.set_attribute("routing.simulated", True)
            span.set_attribute("routing.experiment.samples", body.requests)
            span.set_attribute("routing.experiment.concurrency", body.concurrency)
            protected = await run_overload_mode(body.requests, body.concurrency, True, state.tracer)
            unprotected = await run_overload_mode(body.requests, body.concurrency, False, state.tracer)
            span.set_attribute("routing.experiment.protected_rejections", protected["rejected"])
            trace_id = f"{trace.get_current_span().get_span_context().trace_id:032x}"
        return {
            "experiment": "overload", "simulation": "bounded in-process mock workload; no Ollama inference",
            "sample_size": body.requests, "offered_concurrency": body.concurrency,
            "started_at": started_at, "execution_ms": round((monotonic() - start) * 1000, 2),
            "rejection_counts": dict(REJECTION_COUNTS),
            "trace_id": trace_id,
            "gateway_capacity": {"active": CHAT_GATE.active, "global": MAX_INFLIGHT_CHATS, "per_team": MAX_TEAM_INFLIGHT_CHATS},
            "protected": protected, "unprotected": unprotected,
        }
    finally:
        await LAB_GATE.release("local-lab")


@app.post("/api/demo/labs/reliability")
async def reliability_experiment(request: Request, body: ReliabilityExperiment):
    unavailable = require_demo(request)
    if unavailable:
        return unavailable
    if not await LAB_GATE.acquire("local-lab"):
        mark_rejection("lab_concurrency")
        return correlate(request, error_response(503, "lab_busy", "Another local experiment is running. Retry shortly.", {"Retry-After": "1"}))
    state = request.app.state

    async def measure(enabled):
        latencies = []
        successes = failures = recoveries = 0
        with state.tracer.start_as_current_span("routing.experiment.reliability") as span:
            span.set_attribute("routing.simulated", True)
            span.set_attribute("routing.experiment.fallback_enabled", enabled)
            span.set_attribute("routing.experiment.failure", body.failure)
            for _ in range(body.samples):
                attempts = []
                providers = [MockFailure(body.failure)]
                if enabled:
                    providers.append(MockRecovery())
                started = monotonic()
                provider, completion = await route(providers, [{"role": "user", "content": "bounded local experiment"}], 8, attempts, monotonic() + 1)
                latency = (monotonic() - started) * 1000
                latencies.append(latency)
                successes += int(completion is not None)
                failures += int(completion is None)
                recoveries += int(completion is not None and len(attempts) > 1)
                LAB_REQUESTS.labels("reliability", "success" if completion is not None else "failure").inc()
                if completion is not None and len(attempts) > 1:
                    LAB_REQUESTS.labels("reliability", "recovered").inc()
            span.set_attribute("routing.experiment.successes", successes)
            span.set_attribute("routing.experiment.failures", failures)
            return {
                "fallback_enabled": enabled, "samples": body.samples,
                "successes": successes, "failures": failures, "recoveries": recoveries,
                "success_rate": successes / body.samples,
                "p50_ms": percentile(latencies, 0.50), "p95_ms": percentile(latencies, 0.95),
                "latencies_ms": [round(value, 2) for value in latencies],
            }

    started = monotonic()
    started_at = int(time())
    try:
        async with asyncio.timeout(12):
            with state.tracer.start_as_current_span("routing.experiment.reliability.comparison") as span:
                fallback_enabled = await measure(True)
                fallback_disabled = await measure(False)
                trace_id = f"{trace.get_current_span().get_span_context().trace_id:032x}"
        return {
            "experiment": "reliability", "simulation": "mock providers only; no Ollama inference",
            "failure": body.failure, "sample_size_per_arm": body.samples,
            "started_at": started_at, "execution_ms": round((monotonic() - started) * 1000, 2),
            "trace_id": trace_id, "fallback_enabled": fallback_enabled,
            "fallback_disabled": fallback_disabled,
        }
    except TimeoutError:
        mark_rejection("lab_deadline")
        return error_response(504, "lab_deadline", "The bounded mock experiment exceeded its 12-second deadline.")
    finally:
        await LAB_GATE.release("local-lab")


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
