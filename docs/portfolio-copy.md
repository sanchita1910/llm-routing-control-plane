# Portfolio demo script and project copy

## 30–60 second screen recording

1. Open the Overview and identify the dashboard as the sanitized public demo.
2. Open Playground, enter a short prompt, and point out the browser-only simulation label.
3. Open Failure Lab, trigger a simulated HTTP 503, and show the labeled failure and mock recovery sequence.
4. Open Request Inspector to show the sanitized recorded request list.
5. Open Observability Lab, show the recorded metrics and redacted trace, then run the bounded overload and reliability simulations.
6. Explain that real Ollama inference and live telemetry are available only in the separate local setup.

## Resume bullets

- Built LLM Routing Control Plane, an OpenAI-compatible local LLM gateway with provider fallback, fictional team API keys, Redis-backed atomic rate limiting, and daily token budgets.
- Developed a React and TypeScript operations dashboard with provider health, controlled failure experiments, request timelines, and Prometheus metrics.
- Added FastAPI, HTTPX, and Redis tracing with Tempo trace search, plus bounded overload and reliability experiments with measured results.
- Implemented global and team-scoped concurrency gates, streamed request limits, bounded inference deadlines, and fail-closed Redis quotas.

## LinkedIn launch draft

I built LLM Routing Control Plane, an AI infrastructure portfolio project that makes LLM routing and failure recovery visible.

The local gateway routes OpenAI-compatible chat requests to Ollama, reserves team budgets atomically in Redis, and exposes metrics and traces through Prometheus and OpenTelemetry. The dashboard includes a controlled failure lab and a request inspector.

The public demo is a static Vercel site with sanitized recorded data and bounded browser simulations. Real Ollama inference remains local; no paid model API keys are required.

[Live demo](https://brisk-delta-bnd8hom-sanchitasuryavanshi-9727.vercel.app) · [Repository](https://github.com/sanchita1910/llm-routing-control-plane) · [Screen recording](ADD_RECORDING_URL)
