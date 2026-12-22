"""Refresh the committed public trace example using a strict metadata allowlist."""
import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
SAFE_KEYS = {
    "http.method", "http.route", "http.status_code", "db.system", "db.operation.name",
    "routing.provider", "routing.provider.outcome", "routing.fallback",
    "routing.simulated", "routing.quota.outcome", "routing.rejection.reason",
}


def sanitize(trace_data, event):
    spans = []
    for span in trace_data.get("spans", []):
        attrs = {key: value for key, value in span.get("attributes", {}).items() if key in SAFE_KEYS}
        offset = max(0, min(30_000, float(span.get("offset_ms", 0))))
        duration = max(0, min(30_000, float(span.get("duration_ms", 0))))
        spans.append({"name": str(span.get("name", "span"))[:80], "offset_ms": round(offset, 2),
                      "duration_ms": round(duration, 2), "status": span.get("status", "Unset"),
                      "attributes": attrs})
    if not spans:
        raise ValueError("Trace has no spans")
    safe_attempts = [{
        "provider": "Ollama", "simulated": False,
        "error": None, "duration_ms": round(max(0, min(30_000, float(attempt["duration_ms"]))), 2),
    } for attempt in event.get("attempts", []) if attempt.get("provider") == "ollama"]
    return {
        "request_id": "recorded-request-01", "trace_id": "recorded-trace-01",
        "provider_outcome": "Successful Ollama completion", "fallback": False,
        "attempts": safe_attempts, "spans": spans[:40],
        "sanitized": True, "simulated": False,
    }


def main():
    load_dotenv(ROOT / ".env", override=False)
    base = os.getenv("GATEWAY_BASE_URL", "http://127.0.0.1:28000").rstrip("/")
    fixture_path = ROOT / "web/src/data/public-demo.json"
    with httpx.Client(timeout=5) as client:
        dashboard = client.get(f"{base}/api/demo/dashboard").raise_for_status().json()
        event = trace = None
        candidates = [item for item in dashboard["history"]
                      if item.get("status") == 200 and item.get("provider") == "ollama"
                      and not item.get("fallback") and item.get("trace_id")][:10]
        for candidate in candidates:
            response = client.get(f"{base}/api/demo/traces/{candidate['trace_id']}")
            if response.is_success and response.json().get("spans"):
                event, trace = candidate, response.json()
                break
        if not event:
            raise SystemExit("No successful non-fallback Ollama trace is currently available in Tempo.")
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    fixture["traces"] = [sanitize(trace, event)]
    fixture_path.write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")
    print("Updated public demo with one sanitized trace; raw identifiers and non-allowlisted attributes were discarded.")


if __name__ == "__main__":
    main()
