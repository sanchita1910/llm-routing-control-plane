# Security and overload protection

LLM Routing Control Plane is a local portfolio application, not a public service. FastAPI binds to `127.0.0.1:28000`; Docker publishes Grafana, Prometheus, Redis, OTLP, and Tempo query ports to loopback only. The API checks request hosts and browser origins, rejects oversized streamed bodies at 16 KiB, validates prompts and output token counts, sets a 30-second overall inference deadline, and returns structured load-shed responses with `Retry-After`.

## Application resource controls

- One process-wide inference gate admits at most 32 chats at a time.
- Each configured team admits at most 8 concurrent chats. Capacity is released in `finally` paths after completion, failure, and timeout.
- Redis atomically applies team rate buckets and daily UTC token reservations. If Redis is unavailable, protected chat requests fail closed.
- A request reserves the model context allowance plus requested output tokens before contacting a provider. Known usage settles idempotently; if provider outcome or usage is uncertain, the reservation remains for the day.
- Prompt text is limited to 4,096 UTF-8 bytes across at most 16 messages; each message is bounded and `max_tokens` is between 1 and 512.
- Observability Lab has its own hard request and concurrency bounds. Its mock control arm does not change the running gateway gate.

## What these controls do not provide

These safeguards reduce application-level resource exhaustion: large request parsing, excess concurrent inference, quota abuse, slow upstream calls, and overload recovery. They do **not** provide comprehensive network-level DDoS mitigation, upstream bandwidth protection, bot filtering, volumetric attack absorption, or multi-region availability. LLM Routing Control Plane intentionally has no Nginx/WAF/Cloudflare/AWS Shield or public ingress layer. Do not expose these loopback services to a network.

## Data handling

`.env` contains generated demo API keys, is ignored by Git, and is set to owner-only file permissions by setup. Structured request history omits prompts and completions and retains at most 200 entries. The trace API returns only an allowlist of span attributes. Redis AOF, request-history retention, Tempo's 72-hour retention, and deletion are documented in the release checklist. Do not put personal, employer, or confidential data in prompts or screenshots.
