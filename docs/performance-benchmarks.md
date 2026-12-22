# Performance and resilience measurements

These are reproducible local snapshots, not production capacity claims. Measurements depend on the Mac, model cache, thermal state, and background activity. The benchmark command and bounds are documented in `scripts/performance_benchmark.py`; mock experiments use `scripts/mock_experiments.py`.

## Matched OpenTelemetry comparison

Both runs used the same local gateway, Redis, `llama3.2:1b`, sequential concurrency 1, a 3-request warmup, 20 measured requests, a one-word readiness prompt, and `max_tokens=8`. A process-only rate-limit override prevented quota interference. Latency comes from Redis-backed gateway request history. Raw samples and host metadata are retained locally and excluded from the public repository.

| Tracing | p50 | p95 (nearest rank) | min–max |
|---|---:|---:|---:|
| Enabled | 28.5 ms | 45.0 ms | 17.9–47.0 ms |
| Disabled | 21.5 ms | 34.9 ms | 17.4–37.7 ms |

In this small run, tracing-enabled p50 was 7.0 ms (+32.6%) higher and p95 was 10.1 ms (+28.9%) higher. The sample is too small and model-local to establish a general instrumentation overhead; Ollama inference and localhost scheduling dominate these observations. Do not extrapolate these values to concurrent or remote workloads.

## Mock-only overload and reliability exercises

The experiments below ran through the live gateway, but every operation used deterministic mock providers. No Ollama inference was used. Raw outputs, including individual latencies and trace IDs, are retained locally and excluded from the public repository.

| Exercise | Offered | Observed result |
|---|---|---|
| Protected overload | 24 requests, concurrency 12, experiment gate capacity 4 | 8 admitted/completed, 16 rejected as concurrency; peak active 4; recovery probe admitted in 13.04 ms |
| Unprotected control | 24 requests, concurrency 12 | 24 admitted/completed, peak active 12; recovery probe admitted in 12.07 ms |
| 503 reliability, fallback on | 8 samples | 8/8 success and recovery (100%); p50 11.12 ms, p95 11.28 ms |
| 503 reliability, fallback off | 8 samples | 0/8 success (0%); p50/p95 0.04 ms |

These checks validate deterministic routing and application admission behavior only. They do not model network traffic, large request bodies, provider saturation, or production load.

## Re-run

With the local services and Ollama model running, activate the project virtual environment and run:

```sh
./scripts/performance_benchmark.py --label otel-enabled --samples 20 --warmup 3
```

The script caps the sample count at 100, requires the requested tracing state, and writes a JSON result under `docs/benchmarks/`. Change tracing only for a matched comparison, then restore the usual setting. Use `./scripts/mock_experiments.py` for bounded mock-only exercises. Those scripts overwrite their named result files; copy results elsewhere first if you need to retain multiple runs.
