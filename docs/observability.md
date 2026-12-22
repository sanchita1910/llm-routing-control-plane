# Observability

LLM Routing Control Plane exports traces from the local FastAPI process to the OpenTelemetry Collector on `127.0.0.1:28004` (OTLP gRPC) or `127.0.0.1:28006` (OTLP HTTP). The Collector forwards traces to Tempo, whose query service is on `127.0.0.1:28005`. Grafana on `127.0.0.1:28001` has provisioned Prometheus and Tempo data sources. Prometheus scrapes gateway metrics from port `28000`.

## Trace content

FastAPI, HTTPX, and Redis instrumentation is enabled by default. Custom spans cover authentication outcome, quota reservation and settlement, routing, provider attempts, request rejection, and bounded experiments. Request IDs are attached to request and routing spans and linked to the persisted request history; trace IDs are returned in `X-Trace-ID` and shown in Request Inspector. Observability Lab accepts a request ID or trace ID and retrieves the span tree from Tempo.

Prompts, completions, bearer tokens, Redis command arguments, and API-key values are not intentionally added to custom span attributes or structured request history. The Trace Explorer API applies an attribute allowlist before returning span data. Provider/model names, HTTP route/status, database operation, simulated-failure classification, team ID, and duration may appear. Failure Lab and experiment injection is labeled as simulated.

Set `OTEL_ENABLED=0` in the gateway process environment to disable SDK, FastAPI, HTTPX, and Redis tracing for controlled local comparisons. The default is enabled. Application metrics and request accounting remain enabled when tracing is disabled. Restart only the LLM Routing Control Plane gateway after changing this value; do not edit telemetry services for the comparison.

## Observability Lab endpoints

- `GET /api/demo/traces/{request-or-trace-id}` maps retained request IDs to trace IDs and returns safe span timing and attributes plus a Grafana Tempo URL.
- `GET /api/demo/labs/status` reports the current process's admission capacity, active gateway chats, rejection counters, and trace setting.
- `POST /api/demo/labs/overload` accepts at most 48 mock operations and offered concurrency at most 12. It compares the same `ConcurrencyGate` implementation configured with a four-operation cap against a harness-only control arm. The control arm is bounded by the user-selected concurrency and never calls the live gateway or Ollama. It returns counts, actual measured operation latency, recovery probe latency, counters, and a trace ID.
- `POST /api/demo/labs/reliability` runs 1–8 sequential samples per arm against deterministic mock providers, comparing fallback enabled and disabled for HTTP 429, HTTP 503, or a bounded timeout. It returns sample size, success/failure/recovery counts, measured p50/p95, duration, and trace ID.

Prometheus metrics include `routing_rejections_total`, `routing_quota_rejections_total`, `routing_inflight_chats`, `routing_lab_requests_total`, `routing_lab_rejections_total`, and `routing_lab_active_requests`. Lab metrics are separate from real gateway request, fallback, and provider metrics.

## Limits

Trace search depends on the 200-entry Redis request-history window when searching by request ID. Trace IDs can be queried directly for older traces until Tempo retention expires (72 hours by default). Batch export can take a short interval before a newly created trace is searchable. Collector or Tempo downtime does not block model requests; it can delay or lose trace export. Keep the listener ports bound to loopback.
