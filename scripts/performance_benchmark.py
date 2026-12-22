"""Run a bounded sequential Ollama latency sample against the local gateway."""
import argparse
import json
import math
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


def percentile(values, fraction):
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(len(ordered) * fraction) - 1)], 2)


def cpu_description():
    try:
        return subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        return platform.processor() or platform.machine()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", choices=("otel-enabled", "otel-disabled"), required=True)
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--warmups", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 5 <= args.samples <= 100 or not 1 <= args.warmups <= 10:
        parser.error("Use 5–100 measured samples and 1–10 warm-ups.")

    base = os.getenv("NEXUSAI_BASE_URL", "http://127.0.0.1:28000")
    model = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
    key = os.getenv("STUDIO_API_KEY", "")
    if not key:
        raise SystemExit("STUDIO_API_KEY is missing; run gateway.setup first.")

    values = []
    with httpx.Client(timeout=60) as client:
        status = client.get(f"{base}/api/demo/labs/status").raise_for_status().json()
        expected = args.label == "otel-enabled"
        if status["tracing_enabled"] is not expected:
            raise SystemExit(f"Expected tracing_enabled={expected}, found {status['tracing_enabled']}.")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        body = {"model": model, "messages": [{"role": "user", "content": "Reply with one word: ready."}], "max_tokens": 8}
        for index in range(args.warmups + args.samples):
            response = client.post(f"{base}/v1/chat/completions", headers=headers, json=body)
            response.raise_for_status()
            if response.headers.get("x-gateway-provider") != "ollama":
                raise SystemExit("Benchmark sample did not complete through Ollama.")
            request_id = response.headers.get("x-request-id")
            if not request_id:
                raise SystemExit("Gateway did not return X-Request-ID.")
            history = client.get(f"{base}/api/demo/dashboard").raise_for_status().json()["history"]
            event = next((entry for entry in history if entry["id"] == request_id), None)
            if event is None:
                raise SystemExit("Authoritative gateway history was unavailable; sample discarded.")
            if event["fallback"] or event["status"] != 200:
                raise SystemExit("Expected a successful no-fallback Ollama sample.")
            if index >= args.warmups:
                values.append(event["latency_ms"])

    machine = {
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "cpu": cpu_description(),
        "memory_bytes": os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"),
    }
    result = {
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "label": args.label,
        "tracing_enabled": args.label == "otel-enabled",
        "model": model,
        "machine": machine,
        "state": "warm sequential local Ollama requests through FastAPI and Redis; no injected failures",
        "prompt": "Reply with one word: ready.",
        "max_tokens": 8,
        "warmup_count": args.warmups,
        "sample_count": len(values),
        "sequential_concurrency": 1,
        "rate_limit_override": "STUDIO_PER_MINUTE=600 and STUDIO_BURST=64 for both matched runs",
        "latency_source": "authoritative Redis-backed gateway request history latency_ms",
        "median_ms": percentile(values, 0.50),
        "p95_nearest_rank_ms": percentile(values, 0.95),
        "min_ms": min(values),
        "max_ms": max(values),
        "samples_ms": values,
    }
    target = args.output if args.output.is_absolute() else ROOT / args.output
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")
    print(f"n={len(values)} p50={result['median_ms']} ms p95={result['p95_nearest_rank_ms']} ms")


if __name__ == "__main__":
    main()
