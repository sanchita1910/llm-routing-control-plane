<div align="center">

# LLM Routing Control Plane

### A local-first LLM gateway with observable fallback routing

Route OpenAI-compatible chat requests to Ollama, enforce team-scoped limits with Redis, and inspect provider behavior through a custom operations dashboard.

[**Open the live demo**](https://brisk-delta-bnd8hom-sanchitasuryavanshi-9727.vercel.app) · [Source on GitHub](https://github.com/sanchita1910/llm-routing-control-plane) · [Quick start](#quick-start) · [Architecture](#architecture) · [Metric guide](docs/observability-dashboard.md)

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![React and TypeScript](https://img.shields.io/badge/UI-React%20%2B%20TypeScript-3178C6?logo=typescript&logoColor=white)
![Vercel](https://img.shields.io/badge/Demo-Vercel-black?logo=vercel)

</div>

---

## Why LLM Routing Control Plane

LLM Routing Control Plane applies familiar infrastructure practices to AI requests. Every chat call passes through a small FastAPI gateway that authenticates fictional demo teams, reserves a daily token budget, routes to a provider, records measured usage, and exposes request and trace details.

The local project uses native Ollama for real inference, Redis for atomic limits, Prometheus for metrics, and OpenTelemetry with Tempo for traces. A separate Vercel deployment presents a sanitized portfolio demo: its interactions are explicitly labeled browser simulations and it never connects to the local machine or services.

## Live portfolio demo

**[Launch LLM Routing Control Plane](https://brisk-delta-bnd8hom-sanchitasuryavanshi-9727.vercel.app)**

The public build includes the same six dashboard views. It uses a committed sanitized historical benchmark and trace, while playground, failure, overload, and reliability interactions run as bounded simulations in the browser. It does not send prompts to a model or make requests to a live gateway backend.

## Dashboard

| Overview | Playground |
|---|---|
| ![Public overview with sanitized benchmark data](docs/screenshots/12-public-overview.png) | ![Browser-only public playground simulation](docs/screenshots/14-public-playground.png) |

| Failure Lab | Live Observability |
|---|---|
| ![Clearly labeled simulated failure and recovery](docs/screenshots/13-public-failure-lab.png) | ![Sanitized historical metrics and N/A values](docs/screenshots/10-public-observability-live.png) |

| Sanitized Trace Explorer | Bounded Overload Experiment |
|---|---|
| ![Recorded trace with identifiers redacted](docs/screenshots/11-public-recorded-trace.png) | ![Bounded browser-only overload experiment](docs/screenshots/16-public-overload-lab.png) |

The Observability Lab has four tabs: **Live Metrics**, **Trace Explorer**, **Overload Lab**, and **Reliability Experiments**. Local measurements come from Prometheus and Tempo. Public recorded measurements and isolated mock results are labeled separately; unavailable values display as N/A.

## Capabilities

- OpenAI-compatible, non-streaming, text-only `POST /v1/chat/completions` and `GET /v1/models`
- Native Ollama inference on macOS with the lightweight `llama3.2:1b` model by default
- Provider abstraction with deterministic mock HTTP 429, HTTP 503, and timeout failures followed by Ollama fallback
- Fictional Studio and Research teams with gateway-issued API keys
- Redis-backed atomic token-bucket rate limits and daily UTC token budgets with reservation and settlement
- Global and per-team inference admission, streamed body limits, bounded deadlines, and structured load-shedding errors
- React, TypeScript, and Recharts dashboard with Overview, Playground, Failure Lab, Request Inspector, Teams & Limits, and Observability Lab
- Prometheus request, latency, provider, quota, token, process, and rejection metrics
- OpenTelemetry FastAPI, HTTPX, Redis, and custom routing spans; Tempo trace lookup and correlation
- Bounded mock-only overload and fallback-on/off reliability experiments
- Static Vercel demo with sanitized recorded data, restrictive browser headers, and no backend connection

## Architecture

```mermaid
flowchart LR
  subgraph Local[Local macOS project]
    Browser[React dashboard] --> Gateway[FastAPI gateway]
    Client[OpenAI-compatible client] --> Gateway
    Gateway -->|atomic budgets and rate limits| Redis[(Redis with AOF)]
    Gateway --> Ollama[Native Ollama]
    Gateway -->|controlled Failure Lab only| Mock[Deterministic mock provider]
    Mock -->|429 / 503 / timeout| Gateway
    Prometheus -->|scrape| Gateway
    Gateway -->|OTLP traces| Collector[OTel Collector]
    Collector --> Tempo[Grafana Tempo]
    Grafana --> Prometheus
    Grafana --> Tempo
  end
  subgraph Public[Public Vercel demo]
    CDN[Static React build] --> Fixture[Sanitized recorded fixture]
    CDN --> Sim[Bounded browser-only simulations]
  end
```

The public site is isolated from the local system. It has no API route, serverless inference function, Redis connection, or telemetry endpoint. See the detailed [public deployment and future cloud design](docs/public-demo-deployment.md).

## Quick start

### Requirements

- macOS 14 or newer, Apple Silicon or Intel
- Python 3.12 and Node.js 22 or later
- Docker Desktop with Compose
- Ollama for macOS

Ollama runs natively for local hardware acceleration. Redis, Prometheus, Grafana, the OTLP Collector, and Tempo run on the project’s isolated Docker network with separate persistent volumes.

### Run locally

From the repository root:

```sh
cp .env.example .env
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m gateway.setup
```

Setup creates local demo team keys in `.env`. Keep that file private; it is ignored by Git and set to owner-only permissions.

Start Docker Desktop and Ollama:

```sh
docker compose --project-name llm-routing-control-plane up -d --wait
ollama serve
```

In another terminal:

```sh
ollama pull llama3.2:1b
cd web
npm ci
npm run build
cd ..
./start.sh
```

Open [http://127.0.0.1:28000](http://127.0.0.1:28000). FastAPI docs are at [http://127.0.0.1:28000/docs](http://127.0.0.1:28000/docs).

| Local service | Address |
|---|---|
| Gateway and dashboard | `127.0.0.1:28000` |
| Grafana | `127.0.0.1:28001` |
| Prometheus | `127.0.0.1:28002` |
| Redis | `127.0.0.1:28003` |
| OTLP gRPC | `127.0.0.1:28004` |
| Tempo query | `127.0.0.1:28005` |
| OTLP HTTP | `127.0.0.1:28006` |
| Native Ollama | `127.0.0.1:11434` |

All locally published ports are loopback-only. Ports, volumes, Redis storage, and the Docker network are dedicated to this project.

### Frontend development

With the local gateway running:

```sh
cd web
npm ci
npm run dev
```

Vite binds to loopback and proxies demo API routes to the local gateway. The local build writes to `web/dist`; it remains separate from the Vercel build output in `web/dist-public`.

### Public demo build

To build and scan the static Vercel-compatible output locally:

```sh
cd web
npm ci
npm run check:public
```

For Vercel, use `web` as the project root. The configured build checks TypeScript, builds public mode, and scans generated assets for local service URLs, credential patterns, and the local account identifier.

## API example

Use a local demo key from `.env`:

```sh
curl http://127.0.0.1:28000/v1/chat/completions \
  -H "Authorization: Bearer $STUDIO_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"llama3.2:1b","messages":[{"role":"user","content":"Explain fallback routing in one sentence."}],"max_tokens":96}'
```

Successful responses include `X-Gateway-Provider`; every request includes `X-Request-ID`. The OpenAI-style response contains provider-reported token usage.

## Verification

Run the automated checks from the repository root:

```sh
.venv/bin/python -m pytest -q
cd web && npm run build
cd web && npm run check:public
cd web && npx playwright install chromium && npx playwright test
cd .. && docker compose --project-name llm-routing-control-plane config --quiet
```

Backend integration tests use the isolated local Redis, gateway, Ollama, Prometheus, and Tempo services. The local Playwright test submits real Ollama inference and exercises failure recovery, trace search, and bounded experiments. The public Playwright test verifies all six views and checks that no API or private-service requests are made.

Validation evidence and requirement mapping are in [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md). The [metric guide](docs/observability-dashboard.md) explains source data, units, windows, percentile calculations, and missing values. See [docs/observability.md](docs/observability.md) for tracing and retention, and [docs/security-overload.md](docs/security-overload.md) for resource controls.

## Performance and limitations

Measured local baselines were captured during validation. Raw samples and host-specific benchmark artifacts are kept locally and excluded from the public repository; the public demo uses a sanitized recorded fixture. These are short sequential observations on one local machine, not capacity guarantees.

The gateway intentionally supports non-streaming, text-only chat. Tool calls, hosted OpenAI/Anthropic adapters, public API access, and network-level DDoS mitigation are outside the current scope. No paid model API keys are required.

## Portfolio materials

A repeatable demo script, resume bullets, and LinkedIn launch draft are in [docs/portfolio-copy.md](docs/portfolio-copy.md). Cost estimates, Vercel prerequisites, and optional full-stack cloud design are in [docs/public-demo-deployment.md](docs/public-demo-deployment.md).

---

<div align="center">

Built as an independent AI infrastructure portfolio project. No employer code, credentials, or services are part of the public demo.

</div>
