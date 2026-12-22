"""Read-only adapters for the existing Prometheus, Collector, and Tempo services."""
import asyncio
import os
from time import time

import httpx


WINDOWS = {
    "5m": ("5m", 15),
    "15m": ("15m", 30),
    "1h": ("1h", 60),
    "6h": ("6h", 300),
    "24h": ("24h", 900),
}


def _value(payload):
    """Return a finite Prometheus scalar, preserving missing data as None."""
    try:
        result = payload["data"]["result"]
        if not result:
            return None
        raw = result[0].get("value", [None, None])[1]
        parsed = float(raw)
        return parsed if parsed == parsed and abs(parsed) != float("inf") else None
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _vector(payload, key):
    try:
        rows = payload["data"]["result"]
        output = []
        for row in rows:
            raw = row.get("value", [None, None])[1]
            parsed = float(raw)
            if parsed == parsed and abs(parsed) != float("inf"):
                labels = row.get("metric", {})
                output.append({label: labels.get(label) for label in ("status", "provider", "result", "reason", "operation", "le") if labels.get(label) is not None} | {"value": parsed})
        return output
    except (KeyError, IndexError, TypeError, ValueError):
        return []


def _histogram_buckets(rows):
    output = []
    cumulative = 0.0
    for row in sorted(rows, key=lambda item: float(item.get("le", "+Inf"))):
        current = row["value"]
        output.append({
            "label": "∞" if row.get("le") == "+Inf" else f"≤{n_ms(float(row['le']) * 1000)} ms",
            "le": row.get("le"), "value": max(0, current - cumulative),
        })
        cumulative = current
    return output


async def read_observability(request, window="15m"):
    """Build a bounded, low-cardinality view from existing Prometheus and Tempo."""
    duration, step = WINDOWS[window]
    state = request.app.state
    prometheus = os.getenv("PROMETHEUS_API_URL", "http://127.0.0.1:28002/api/v1").rstrip("/")
    queries = {
        "requests_total": f"sum(increase(routing_requests_total[{duration}]))",
        "request_rate": f"sum(rate(routing_requests_total[{duration}]))",
        "error_rate": f"sum(rate(routing_requests_total{{status!~\"2..\"}}[{duration}])) / sum(rate(routing_requests_total[{duration}]))",
        "latency_avg": f"sum(rate(routing_request_seconds_sum[{duration}])) / sum(rate(routing_request_seconds_count[{duration}])) * 1000",
        "latency_p50": f"histogram_quantile(0.50, sum by (le) (rate(routing_request_seconds_bucket[{duration}]))) * 1000",
        "latency_p95": f"histogram_quantile(0.95, sum by (le) (rate(routing_request_seconds_bucket[{duration}]))) * 1000",
        "latency_p99": f"histogram_quantile(0.99, sum by (le) (rate(routing_request_seconds_bucket[{duration}]))) * 1000",
        "active": "routing_inflight_chats",
        "fallback_attempts": f"sum(increase(routing_fallbacks_total[{duration}]))",
        "fallback_recoveries": f"sum(increase(routing_fallback_recoveries_total[{duration}]))",
        "prompt_tokens": f"sum(increase(routing_prompt_tokens_total[{duration}]))",
        "completion_tokens": f"sum(increase(routing_completion_tokens_total[{duration}]))",
        "tokens_per_second": f"sum(rate(routing_completion_tokens_total[{duration}])) / sum(rate(routing_ollama_generation_seconds_sum[{duration}]))",
        "model_load_ms": f"sum(rate(routing_ollama_model_load_seconds_sum[{duration}])) / sum(rate(routing_ollama_model_load_seconds_count[{duration}])) * 1000",
        "prompt_eval_ms": f"sum(rate(routing_ollama_prompt_eval_seconds_sum[{duration}])) / sum(rate(routing_ollama_prompt_eval_seconds_count[{duration}])) * 1000",
        "generation_ms": f"sum(rate(routing_ollama_generation_seconds_sum[{duration}])) / sum(rate(routing_ollama_generation_seconds_count[{duration}])) * 1000",
        "gateway_overhead_ms": f"sum(rate(routing_gateway_overhead_seconds_sum[{duration}])) / sum(rate(routing_gateway_overhead_seconds_count[{duration}])) * 1000",
        "process_cpu": "rate(routing_gateway_process_cpu_seconds[5m])",
        "process_memory": "routing_gateway_process_resident_memory_bytes",
        "process_uptime": "routing_gateway_process_uptime_seconds",
        "otel_sent_spans": f"sum(increase(otelcol_exporter_sent_spans_total[{duration}]))",
        "otel_failed_spans": f"sum(increase(otelcol_exporter_send_failed_spans_total[{duration}]))",
        "stored_spans": f"sum(increase(tempo_distributor_spans_received_total[{duration}]))",
    }
    vector_queries = {
        "statuses": (f"sum(increase(routing_requests_total[{duration}])) by (status)", "status"),
        "provider_attempts": (f"sum(increase(routing_provider_attempts_total[{duration}])) by (provider,result)", "provider"),
        "provider_p95": (f"histogram_quantile(0.95, sum by (le,provider) (rate(routing_provider_seconds_bucket[{duration}]))) * 1000", "provider"),
        "rejections": (f"sum(increase(routing_rejections_total[{duration}])) by (reason)", "reason"),
        "quota_latency": (f"sum by (operation) (rate(routing_quota_operation_seconds_sum[{duration}])) / sum by (operation) (rate(routing_quota_operation_seconds_count[{duration}])) * 1000", "operation"),
        "latency_histogram": (f"sum(increase(routing_request_seconds_bucket[{duration}])) by (le)", "le"),
    }
    series_queries = {
        "traffic": f"sum(rate(routing_requests_total[{duration}]))",
        "latency_p95": f"histogram_quantile(0.95, sum by (le) (rate(routing_request_seconds_bucket[{duration}]))) * 1000",
    }
    client = state.prometheus_client

    async def query(expr):
        response = await client.get(f"{prometheus}/query", params={"query": expr})
        response.raise_for_status()
        payload = response.json()
        if payload.get("status") != "success":
            raise ValueError("Prometheus query failed")
        return payload

    names = list(queries)
    expressions = list(queries.values())
    vector_names = list(vector_queries)
    expressions.extend(vector_queries[name][0] for name in vector_names)
    series_names = list(series_queries)
    expressions.extend(series_queries[name] for name in series_names)
    try:
        results = await asyncio.gather(*(query(expr) for expr in expressions))
        values = {name: _value(results[i]) for i, name in enumerate(names)}
        vectors = {
            name: _vector(results[len(names) + i], vector_queries[name][1])
            for i, name in enumerate(vector_names)
        }
        now = time()

        async def range_query(expr):
            response = await client.get(f"{prometheus}/query_range", params={
                "query": expr, "start": now - int(duration[:-1]) * {"m": 60, "h": 3600}[duration[-1]],
                "end": now, "step": step,
            })
            response.raise_for_status()
            payload = response.json()
            if payload.get("status") != "success":
                raise ValueError("Prometheus range query failed")
            rows = payload.get("data", {}).get("result", [])
            if not rows:
                return []
            return [{"time": int(float(ts) * 1000), "value": float(value)} for ts, value in rows[0].get("values", []) if value not in ("NaN", "+Inf", "-Inf")]

        series = dict(zip(series_names, await asyncio.gather(*(range_query(expr) for expr in series_queries.values()))))
        tempo_ready = False
        try:
            ready = await state.tempo_client.get(os.getenv("TEMPO_READY_URL", "http://127.0.0.1:28005/ready"))
            tempo_ready = ready.is_success
        except httpx.HTTPError:
            pass
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {"window": window, "source": "Prometheus unavailable", "available": False}

    active = values["active"]
    cpu = values["process_cpu"]
    saturation = active / state.max_inflight_chats if active is not None else None
    histogram = _histogram_buckets(vectors["latency_histogram"])
    return {
        "window": window,
        "available": True,
        "source": "live Prometheus scrape of LLM Routing Control Plane gateway",
        "sampled_at": now,
        "golden_signals": {
            "traffic_rps": values["request_rate"],
            "requests_in_window": values["requests_total"],
            "error_rate": values["error_rate"],
            "latency_avg_ms": values["latency_avg"],
            "latency_p50_ms": values["latency_p50"],
            "latency_p95_ms": values["latency_p95"],
            "latency_p99_ms": values["latency_p99"],
            "active_requests": active,
            "saturation_ratio": saturation,
        },
        "providers": _provider_metrics(vectors["provider_attempts"], vectors["provider_p95"]),
        "fallback": {
            "attempts": values["fallback_attempts"],
            "recoveries": values["fallback_recoveries"],
            "recovery_rate": _ratio(values["fallback_recoveries"], values["fallback_attempts"]),
        },
        "tokens": {
            "input": values["prompt_tokens"], "output": values["completion_tokens"],
            "inference_tokens_per_second": values["tokens_per_second"],
        },
        "durations": {
            "model_load_ms": values["model_load_ms"], "prompt_eval_ms": values["prompt_eval_ms"],
            "generation_ms": values["generation_ms"], "gateway_overhead_ms": values["gateway_overhead_ms"],
            "quota_operations_ms": {row.get("operation"): row["value"] for row in vectors["quota_latency"] if row.get("operation")},
        },
        "rejections": vectors["rejections"],
        "capacity": {
            "active_global": int(active) if active is not None else None,
            "limit_global": state.max_inflight_chats,
            "limit_per_team": state.max_team_inflight_chats,
            "active_by_team": {team_id: state.chat_gate.by_team.get(team_id, 0) for team_id in state.teams},
        },
        "process": {
            "cpu_cores": cpu,
            "memory_bytes": values["process_memory"],
            "uptime_seconds": values["process_uptime"],
        },
        "telemetry": {
            "tracing_enabled": state.tracing_enabled,
            "collector_exported_spans": values["otel_sent_spans"],
            "collector_failed_spans": values["otel_failed_spans"],
            "tempo_spans_ingested": values["stored_spans"],
            "tempo_ready": tempo_ready,
        },
        "series": series,
        "distributions": {"status_codes": vectors["statuses"], "latency_buckets": histogram},
        "definitions": {
            "window": f"Prometheus range {duration}; rates are per second and increase values cover the selected window.",
            "percentiles": "Prometheus histogram_quantile over cumulative gateway duration buckets; approximate, server-side.",
            "gateway_overhead": "Gateway request duration minus measured sequential provider-attempt durations; includes quota and framework work.",
            "availability": "Successful provider attempts divided by recorded provider attempts in the selected window.",
        },
    }


def _ratio(numerator, denominator):
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return numerator / denominator


def n_ms(value):
    return f"{int(value)}" if value.is_integer() else f"{value:g}"


def _provider_metrics(attempt_rows, latency_rows):
    names = sorted({row.get("provider") for row in attempt_rows if row.get("provider")})
    output = []
    for name in names:
        rows = [row for row in attempt_rows if row.get("provider") == name]
        total = sum(row["value"] for row in rows)
        success = sum(row["value"] for row in rows if row.get("result") == "success")
        errors = total - success
        latency = next((row["value"] for row in latency_rows if row.get("provider") == name), None)
        output.append({
            "provider": name, "attempts": total, "successes": success, "errors": errors,
            "availability": _ratio(success, total), "error_rate": _ratio(errors, total), "p95_ms": latency,
        })
    return output
