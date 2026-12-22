# V1.0 validation record

This document now points to the final release review to keep automated and manual evidence in one canonical checklist.

- Current automated result: **22 passed in 16.89 seconds** (`.venv/bin/python -m pytest -q`).
- React build and TypeScript validation: passed (`cd web && npm run build`).
- Browser end-to-end walkthrough: **1 passed** (`cd web && npm run test:e2e`), including the six dashboard views, live Ollama, simulated fallback, Tempo trace retrieval, bounded labs, and mobile overflow check.
- Dependency audit: **0 vulnerabilities** (`cd web && npm audit`).
- Compose configuration: passed (`docker compose --project-name llm-routing-control-plane config --quiet`).
- Python compilation: passed (`python3 -m py_compile gateway/*.py`).

The full acceptance mapping, real Redis restart/downtime evidence, telemetry checks, browser screenshots, and known scope limits are in [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md). Actual tracing comparison and mock experiment measurements are in [performance-benchmarks.md](performance-benchmarks.md).
