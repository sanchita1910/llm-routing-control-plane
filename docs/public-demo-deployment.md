# Separate public portfolio demo

Status: **claimed and transferred to the user’s Vercel account**. The user’s Vercel dashboard screenshot shows the production deployment as Ready. The deployed app code came from local commit `3e2602e`; its temporary URL is now claimed. The claim URL is intentionally not stored in this repository. The local LLM Routing Control Plane project remains the source of truth for Ollama, Redis enforcement, Prometheus, OpenTelemetry, Grafana, and Tempo. Public mode is a static build with committed, sanitized historical measurements and browser-only simulations. No Vercel function or public API is configured.

## Public build boundary

Configure a Vercel project with its **Root Directory** set to `web`. The project uses [web/vercel.json](../web/vercel.json): `npm ci`, `npm run check:public`, `dist-public`, an SPA rewrite, and restrictive browser headers. The check runs TypeScript and the public Vite build, then rejects local service addresses/ports, API-key patterns, and the local account identifier from the output.

The deployment contains the existing React/TypeScript dashboard and all six views. Public mode reads only [public-demo.json](../web/src/data/public-demo.json), which contains 20 historical local Ollama benchmark samples and a recorded trace scrubbed by [sanitize_public_trace.py](../scripts/sanitize_public_trace.py). Raw request IDs, trace IDs, team keys/budgets, prompts, completions, host identity, and local service URLs are excluded. Metrics absent from that captured sample render as N/A.

The Playground and Failure Lab run an explicitly labeled browser simulation: the prompt stays in memory in the current tab, and no inference or request is sent. Overload is bounded to 16 mock operations at concurrency 4; reliability trials are bounded to four samples per arm. Trace Explorer reads only the scrubbed fixture. No Vercel Function, FastAPI route, Redis command, Ollama call, Tempo query, or external telemetry request is made by public mode. Client-visible latency is measured in that browser; these experiments are not server performance tests.

No Vercel environment variable is needed. The local Grafana URL is stored only in ignored `web/.env.local` and compiled into development mode only. Public mode hard-sets the Grafana URL to empty. Run the public check without changing the local app build:

```sh
cd web
npm ci
npm run check:public
```

The local build remains separate:

```sh
cp .env.local.example .env.local
npm run build
npm run dev
```

The local build writes `web/dist`, which FastAPI serves on 28000. The public build writes `web/dist-public`; it cannot replace the local dashboard artifact.

## Architecture prepared for approval

```mermaid
flowchart LR
  Browser -->|static JS/CSS + sanitized fixture| Vercel[ Vercel CDN · web root ]
  Browser -->|bounded simulations in tab memory| Browser
  Vercel -. no API routes or secrets .-> None[No backend connection]
```

Vercel's Hobby tier is listed at $0 for personal projects; Pro is listed at $20/month and includes $20 in usage credit. This static build uses no functions, inference, Redis, or telemetry service, so expected platform cost is **$0/month** while within current static bandwidth/build allowances. An optional custom domain, if desired later, is separately purchased. Check the current [Vercel pricing page](https://vercel.com/pricing) and [Hobby plan limits](https://vercel.com/docs/plans/hobby) before choosing a tier; plan limits and terms can change.

### Prerequisites before a future deployment

- Approval of this static-only architecture and review of the sanitized fixture/screenshots.
- A Vercel account and a Git repository connection. Select `web` as project root; do not add environment variables or backend routes.
- If using a custom domain later, control of that domain and DNS access. Vercel supplies HTTPS for configured domains.
- Re-run `npm run check:public` after refreshing recorded data or changing public UI code.

The temporary review deployment was browser-verified, then the user claimed and transferred it; the Vercel dashboard shows Production Deployment: Ready. Vercel CLI is not authenticated in this workspace. A source repository push, automatic Git deployment, custom domain, and full-stack cloud inference are not configured. Future CLI deployments require logging in and linking the local project.

## Optional future full-stack cloud design

This is a separate architecture decision. Keep the public static portfolio build keyless. If real inference is approved later, the UI would call a separately secured HTTPS API origin configured for that environment, not a Vercel serverless function that embeds secrets:

1. Vercel serves the React UI and uses a runtime configuration for the secured API origin.
2. FastAPI runs in a scale-to-zero container service such as Cloud Run. The API adds identity checks, strict CORS for the Vercel domain, quotas, request limits, abuse controls, and secrets-manager integration before public access.
3. Redis is a TLS-protected managed service (for example Upstash) for atomic per-team budgets and rate limiting. Network access is restricted to the gateway.
4. Ollama runs in an authenticated GPU worker/service that can scale down when idle. The provider abstraction needs a cloud URL/auth adapter; never expose an unauthenticated Ollama port.
5. The existing OpenTelemetry SDK exports through a private, authenticated OTLP Collector. Prometheus-compatible metrics and traces feed Grafana and Tempo (self-managed with persistent storage, or a managed Grafana Cloud stack). Grafana/Tempo are not public anonymous services.
6. Add secret rotation, quotas/billing alerts, data retention/deletion, TLS, restricted network paths, and an operational owner. Validate cross-origin auth, Redis fail-closed behavior, trace redaction, GPU cold starts, and overload limits in a staging environment.

The local `.env`, team keys, Redis volume, traces, history, and Ollama host are never copied into a cloud deployment. Cloud CORS, API authentication, telemetry export credentials, Redis TLS, model hosting, and persistent observability are separate deployment work; the present project is not configured for them.

### Rough monthly cost scenarios (USD)

Prices below were checked on 2026-12-16 and are estimates, not quotes. Region, taxes, data transfer, retention, discounts, bursts, idle workers, and service minimums change the total.

| Component | Occasional portfolio use | Warm / sustained use |
|---|---:|---:|
| Vercel static UI | $0 Hobby; Pro is $20/month if its features are needed | $0 or $20+ plan/usage |
| FastAPI container, 1 vCPU / 0.5 GiB, request-billed | ~$0–$20 after applicable free tier | ~$10–$80+ with higher uptime/traffic |
| Managed Redis | $0 within free limits; roughly $1 per extra 500K commands at $0.20 / 100K | ~$10 fixed starter tier or usage-based |
| GPU inference, 16 GB class serverless at $0.58/GPU-hour | 10–30 active hours: about $6–$17 | 100 active hours: about $58; 24/7: about $423 before storage |
| Grafana/Tempo-compatible managed observability | $0 free tier within included ingestion/retention limits | From $19/month plus usage on Grafana Cloud Pro |

An intermittent stack is roughly **$6–$60/month** at low usage, with GPU hours and telemetry ingestion as the main variables. A continuously warm small GPU worker alone is about **$423/month** at $0.58/hour; a 24 GB GPU tier at $0.75/hour is about $548/month. Persistent disks, network transfer, higher retention, additional Redis commands/storage, cloud load balancing, and tax are extra. Cloud Run's own current pricing page includes an Ollama L4 example estimated at $822.40/month for its illustrated daily-peak workload; this underscores that GPU duty cycle and provider choice dominate cost.

Pricing references: [Vercel plans](https://vercel.com/pricing), [Cloud Run pricing](https://cloud.google.com/run/pricing), [Upstash Redis pricing](https://upstash.com/pricing/redis), [Runpod serverless GPU pricing](https://www.runpod.io/pricing), and [Grafana Cloud pricing](https://grafana.com/pricing/). Recheck these and use the chosen provider's calculator after the architecture is approved.

### Full-stack prerequisites

- Cloud account, billing enabled, selected region, verified quotas, and budget alerts.
- Public API domain, TLS, authentication design, CORS allowlist, secret manager, and abuse/rate limits.
- Managed Redis TLS endpoint and credentials, with private ingress to the gateway.
- GPU service with a supported Ollama runtime/model, secure access, cold-start behavior, and explicit scaling ceiling.
- OTLP collector endpoint, auth, metric/trace backends, sampling/retention policy, Grafana access controls, alerting, and data deletion plan.
- Staging tests for API keys, concurrent budgets, Redis downtime, provider timeouts, model load, telemetry outages, and cloud spend limits.
