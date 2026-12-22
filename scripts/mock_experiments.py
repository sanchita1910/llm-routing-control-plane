"""Persist bounded local overload/reliability lab measurements as a JSON artifact."""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("docs/benchmarks/mock-experiments.json"))
    args = parser.parse_args()
    base = os.getenv("GATEWAY_BASE_URL", "http://127.0.0.1:28000")
    with httpx.Client(timeout=15) as client:
        status = client.get(f"{base}/api/demo/labs/status").raise_for_status().json()
        if not status["tracing_enabled"]:
            raise SystemExit("Enable OpenTelemetry before collecting traced mock experiments.")
        overload = client.post(
            f"{base}/api/demo/labs/overload",
            json={"requests": 24, "concurrency": 12},
        ).raise_for_status().json()
        reliability = client.post(
            f"{base}/api/demo/labs/reliability",
            json={"samples": 8, "failure": "503"},
        ).raise_for_status().json()
    result = {
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": "local LLM Routing Control Plane on loopback; mock-only experiment APIs; no Ollama inference",
        "overload": overload,
        "reliability": reliability,
        "limitations": [
            "The mock harness compares the shared concurrency-gate implementation, not network or model capacity.",
            "These short localhost samples are not production-scale or externally representative.",
        ],
    }
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {output.relative_to(ROOT) if output.is_relative_to(ROOT) else output}")
    print(f"overload samples={overload['sample_size']} execution_ms={overload['execution_ms']}")
    print(f"reliability samples/arm={reliability['sample_size_per_arm']} execution_ms={reliability['execution_ms']}")


if __name__ == "__main__":
    main()
