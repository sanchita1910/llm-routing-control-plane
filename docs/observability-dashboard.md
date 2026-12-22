# Observability Lab metric guide

Observability Lab is a read-only view over the existing Prometheus, OpenTelemetry Collector, Tempo, Redis, and Ollama instrumentation. It does not add a second metrics backend. The local dashboard has four tabs: **Live Metrics**, **Trace Explorer**, **Overload Lab**, and **Reliability Experiments**. Public mode shows a clearly labeled sanitized historical sample and isolated browser-only experiment outputs; those values are never represented as live gateway measurements.

## Sources and time windows

Local metrics are queried from Prometheus through `GET /api/demo/observability?window=5m|15m|1h|6h|24h`. Prometheus scrapes the gateway and Collector. Tempo readiness and retained trace spans are read from the existing Tempo service. Request and provider metrics use Prometheus counters and histograms. A range selector is available for the Prometheus-backed time series; a metric is `N/A` when no series/sample exists or the backing query is unavailable. Zero is used only when a valid counter query reports zero.

Prometheus histograms are cumulative buckets. Dashboard histograms difference adjacent buckets to show per-bucket counts. p50/p95/p99 use Prometheus `histogram_quantile` over the gateway duration histogram and selected range. These are estimates bounded by bucket resolution and scrape coverage, not exact raw-sample quantiles. `rate` uses Prometheus's reset-aware sampled counter calculation; `increase` estimates count change across the selected range and can be fractional. A newly restarted process, scrape gaps, or too few samples can make short-window values unavailable or approximate.

## Metric definitions

| Display | Source and definition | Unit / caveat |
|---|---|---|
| Requests in window / traffic | `routing_requests_total`; `increase` for range count, `rate` for throughput | requests, requests/second |
| Active requests / saturation | `routing_inflight_chats`; active divided by configured global gateway admission limit | requests; ratio of gateway admission, not Ollama hardware utilization |
| Errors | Non-2xx request counter rate divided by total request rate | ratio; N/A when denominator is absent or zero |
| Average latency | Request duration histogram sum rate / count rate | milliseconds; includes end-to-end gateway request duration |
| p50, p95, p99 | `histogram_quantile` over request duration buckets | milliseconds; approximate bucket-based percentiles |
| Provider availability / errors | Successful or non-success provider attempt counters divided by all attempts, grouped by bounded provider and result labels | ratio over observed attempts; this is attempt success, not an uptime probe |
| Provider p95 | `routing_provider_seconds` histogram grouped by provider | milliseconds; approximate; only observed attempts |
| Fallback attempts / recoveries | Fallback and successful-recovery counters | requests; recovery rate = recovered / fallback attempts |
| Input / output tokens | Successful response token counters | tokens in selected range; provider-reported values |
| Inference tokens/second | Completion-token rate divided by Ollama generation-seconds rate | generated tokens/second, aggregated; N/A without both measurements |
| Model load / prompt eval / generation | Timing fields reported by Ollama and recorded in duration histograms | milliseconds; only when Ollama provides those fields |
| Gateway overhead | End-to-end request duration less summed sequential provider-attempt durations | milliseconds; includes authentication, quota work, routing/framework and response handling; timer overlap or missing provider timing can limit precision |
| Redis quota operation | Instrumented quota reservation/settlement operation histogram | milliseconds; observed operations only |
| Rejections | Bounded rejection reason counter: rate, budget, payload, concurrency and related fixed reasons | requests in range; lab mock rejections are displayed separately |
| Capacity | Active process-local global/team admissions and configured limits | requests; a single local gateway process, not a cluster-wide capacity claim |
| CPU / memory / uptime | Gateway process metrics sampled at `/metrics` scrape | CPU cores used over sample, resident bytes, seconds; process-level, not host-wide |
| Collector export / Tempo | Existing Collector sent/failed span counters, Tempo received-span counter and readiness endpoint | spans in range and ready state; not trace completeness proof |

Ollama's model-load, prompt-evaluation, and generation timing fields are provider-reported nanoseconds converted to seconds before Prometheus observes them. Redis operation timing covers the wrapped quota calls, not unrelated Redis traffic. The gateway overhead histogram is computed per request after provider attempts; nested tracing spans must not be added together to derive end-to-end latency because parent and child spans overlap by design.

## Cardinality and data boundaries

Prometheus labels are bounded to status, fixed provider names, fixed result classes, and fixed operation/rejection categories. No request ID, trace ID, prompt, completion, API key, or arbitrary team identifier is used as a metric label. Team capacity is read from the current local process state rather than creating per-team Prometheus series. Request Inspector and Trace Explorer use the existing sanitized API responses and Tempo retention limits documented in [observability.md](observability.md).

The public Vercel-compatible build uses the committed fixture in `web/src/data/public-demo.json`. It strips request/trace identifiers, team credentials and budgets, prompts, completions, host identity, and private endpoint data. Its displayed benchmark is labeled historical; unsupported metrics are N/A. Public overload and reliability tabs run bounded browser-only mocks with separate labels. See [public demo deployment](public-demo-deployment.md).
