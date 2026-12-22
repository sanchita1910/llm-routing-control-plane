# LLM Routing Control Plane final validation and release review

Review date: 2026-12-22 (local time). Local checks ran against the isolated LLM Routing Control Plane stack. A static-only Vercel deployment was created, browser-verified, and then claimed and transferred by the user; their dashboard screenshot shows Production Deployment: Ready. A sanitized snapshot is now on the personal GitHub repository. No unrelated services were changed. Validated baseline `5ab1d8d` remains an ancestor; deployed app code is commit `3e2602e`.

Statuses mean: **PASS** = verified with the evidence shown; **FAIL** = checked and failed; **BLOCKED** = could not be checked due to an external dependency; **NOT IMPLEMENTED** = intentionally outside this release. The checklist records known limits rather than treating them as passes.

## Release checks

| Area | Status | Evidence / notes |
|---|---|---|
| Baseline preserved | PASS | `git log` retains validated commit `5ab1d8d` as an ancestor; project changes are recorded in separate local commits. |
| LLM Routing Control Plane service/process isolation | PASS | `docker compose --project-name llm-routing-control-plane ps`; gateway listens on 127.0.0.1:28000, dedicated Compose project/network/volumes and Redis data. No other project services were stopped or changed. |
| Dedicated port map | PASS | Compose maps 28001 Grafana, 28002 Prometheus, 28003 Redis, 28004 OTLP gRPC, 28005 Tempo query, 28006 OTLP HTTP to loopback. Ollama remains native on 11434. `docker compose ... config --quiet` passed. |
| React production build | PASS | `cd web && npm run build` passed with TypeScript check. Vite reports a 679.04 kB minified JS chunk; optimization remains deferred because no performance issue was established. |
| Browser views and live integration | PASS | `cd web && npx playwright test`: 1 Playwright test passed. It visits all six views, submits real Ollama chat, simulates fallback, checks trace/experiments and mobile viewport overflow; updated screenshots are in `docs/screenshots/`. |
| Backend tests | PASS | `.venv/bin/python -m pytest -q`: 27 passed in 25.06 seconds, including real Prometheus/Gateway metric accuracy checks against the isolated local services. `python3 -m py_compile gateway/*.py` passed. |
| npm dependency audit | PASS | `cd web && npm audit --omit=dev`: 0 vulnerabilities. |
| Live Ollama completion | PASS | Live gateway and Playwright integration submit a prompt and inspect response metadata. |
| Simulated 429/503/timeout fallback | PASS | Provider integration tests verify each mock failure, Ollama recovery, provider attempt history, simulation markers and trace correlation. The UI labels failures as simulated. |
| Failure Lab outcome is evidence-based | PASS | Frontend clears prior results before a new operation and only reports success when the corresponding history entry proves it; missing history is reported as unverified. |
| All providers unavailable and overall deadline | PASS | Integration coverage exercises unavailable providers and bounded route deadlines with structured failure responses. |
| Invalid credentials and team separation | PASS | Live invalid-key request is rejected; integration tests verify independent team Redis keys and settlements. |
| Real Redis concurrency, quotas and refill | PASS | Integration tests use Redis Lua reservations under concurrent requests, daily-budget rejection, independent teams, token-bucket rejection/refill, and UTC day rollover. |
| Redis fail-closed behavior | PASS | Stopped only `llm-routing-control-plane-redis-1`; gateway returned structured 503 `redis_unavailable`; restarted that container and verified PONG. |
| Redis persistence across restart | PASS | A namespaced expiring Redis marker survived restarting only the LLM Routing Control Plane Redis container. Gateway history/counters remained available. |
| Gateway restart persistence | PASS | Restarted only the gateway process; Redis-backed dashboard history and counters remained available. |
| Reservation retention for uncertain usage | PASS | Real Redis integration verifies reserved tokens remain charged when settlement is intentionally omitted; provider-timeout policy is documented. |
| Safe startup configuration | PASS | `start.sh` delegates `.env` parsing to python-dotenv in the gateway process; setup preserves existing keys. `.env` is ignored and owner-only. |
| Grafana direct link | PASS | Footer button points directly to the local Grafana URL on 28001. |
| Prometheus/Grafana metrics | PASS | Compose config and live Prometheus scrape target validated; dashboard uses real gateway metrics. Grafana and Prometheus are secondary technical views. |
| OpenTelemetry and Tempo | PASS | Live trace retrieval validates FastAPI, HTTPX, Redis and custom routing spans; the Request Inspector correlates request IDs to trace waterfalls and links to Tempo. Prompt, completion and API-key content are excluded from trace results. |
| Matched tracing benchmark | PASS | 20 warm sequential requests per tracing mode on the same local model/configuration. Results and all samples are recorded in `docs/benchmarks/`; interpretation and reproduction steps are in `docs/performance-benchmarks.md`. |
| Mock overload experiment | PASS | Bounded 24-request experiment compared protected and mock-only control paths; recorded admissions, rejections, peak concurrency, latency and recovery probe in `docs/benchmarks/mock-experiments.json`. |
| Mock fallback reliability experiment | PASS | Eight 503 samples per arm: fallback on recovered 8/8, fallback off succeeded 0/8. Raw results and limitation are documented. |
| Application resource safeguards | PASS | Tests cover streamed request-size limits, prompt/output limits, global/per-team admission control, bounded route deadlines and fail-closed quota checks. |
| Release documentation | PASS | README, API, architecture, observability, overload security, benchmark instructions and this evidence checklist updated. |
| Vercel ownership / source Git push | PASS / DEFERRED | User claimed and transferred the deployment; dashboard shows Production Ready. The clean source snapshot is now pushed to the personal GitHub repository; Vercel Git integration remains unconfigured. |
| Streaming, tool calls, hosted providers | NOT IMPLEMENTED | V1 endpoint remains non-streaming, text-only, and local Ollama/mock. |
| Tailwind utility-based layout | NOT IMPLEMENTED | Dashboard styling is implemented in authored CSS; Tailwind is installed/configured but the views do not yet use its utility classes. |
| Network-level DDoS / public ingress protection | NOT IMPLEMENTED | Project is loopback-only. Application limits do not mitigate volumetric/network attacks; see `docs/security-overload.md`. |
| Large-scale or multi-machine load testing | NOT IMPLEMENTED | Short localhost measurements are not external, concurrent-provider, or capacity tests. |

## Portfolio deployment and observability dashboard additions

The public repository includes screenshots 10–17, sanitized browser-demo evidence, and source documentation. Raw host-specific benchmark JSON and screenshots 01–09 remain local and are excluded by `.gitignore`.

| Area | Status | Evidence / notes |
|---|---|---|
| Public static build separation | PASS | `cd web && npm run check:public`: TypeScript, Vite public build, and static leak scan pass. Public output is isolated in `web/dist-public`; local output remains in `web/dist`. |
| Public browser isolation | PASS | `PUBLIC_E2E=1 PLAYWRIGHT_BASE_URL=http://127.0.0.1:4173 npx playwright test`: 1 test passed across all six views, including bounded browser-only experiments; zero API calls or private service requests. |
| Vercel configuration and deployment | PASS | `web/vercel.json` configures static hosting, SPA rewrite, security headers and public build validation. Deployment from app commit `3e2602e` passed the public Playwright test. The user claimed and transferred it; the dashboard screenshot shows Ready. The source was published to the personal GitHub repository after validation. |
| Public fixture sanitization | PASS | `scripts/sanitize_public_trace.py` generated a trace from actual local Tempo data using an attribute allowlist and replaced identifying IDs; `scripts/check_public_build.py` verifies the build has no service URLs, keys or local account identifier. |
| Observability metric coverage | PASS | Four tabs reuse Prometheus, Tempo and existing instrumentation. Metrics document defines sources, units, percentile approximation, scrape windows, nested spans and unavailable-as-N/A handling. |
| New observability screenshots | PASS | Local-only captures 06–09 are retained outside the public repository. Public captures 10–17 show live metrics fixture, sanitized trace, overview, failure lab, playground, teams, overload and reliability views. |
| Public architecture and cost notes | PASS | `docs/public-demo-deployment.md` documents Vercel prerequisites, static-only cost, optional cloud design and rough cost ranges with linked current price pages. |
| Public build warning | DEFERRED | Vite reports a 686.86 kB minified JS chunk. Bundle splitting is deferred as requested; no measurable performance issue was established. |

## Current outcome

The local portfolio MVP is ready for review and recording. The automated suite, browser integration, build, audit and service configuration pass. The benchmark reports actual observations with their limits. Remaining items are explicitly listed as deferred; this is not a claim of internet-facing or production-scale readiness.

The validated baseline `5ab1d8d` remains intact. App changes are in local commit `3e2602e`; deployment-state documentation was updated after the user confirmed the claim and transfer. The public browser test passed, and the user’s dashboard screenshot shows the deployment Ready. The source was published from a clean snapshot to the personal GitHub repository.
