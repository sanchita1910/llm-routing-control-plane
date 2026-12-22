from gateway.observability import _histogram_buckets, _provider_metrics, _value
from scripts.sanitize_public_trace import sanitize


def test_prometheus_missing_or_non_finite_data_remains_unavailable():
    assert _value({"data": {"result": []}}) is None
    assert _value({"data": {"result": [{"value": [0, "NaN"]}]}}) is None
    assert _value({"data": {"result": [{"value": [0, "3.25"]}]}}) == 3.25


def test_cumulative_histogram_is_converted_to_non_cumulative_buckets():
    values = _histogram_buckets([
        {"le": "1", "value": 5}, {"le": "+Inf", "value": 9},
        {"le": "0.1", "value": 2},
    ])
    assert [row["value"] for row in values] == [2, 3, 4]
    assert sum(row["value"] for row in values) == 9
    assert [row["label"] for row in values] == ["≤100 ms", "≤1000 ms", "∞"]


def test_provider_availability_and_error_rate_use_attempt_counts():
    result = _provider_metrics(
        [
            {"provider": "ollama", "result": "success", "value": 8},
            {"provider": "ollama", "result": "timeout", "value": 2},
        ],
        [{"provider": "ollama", "value": 125}],
    )
    assert result == [{
        "provider": "ollama", "attempts": 10, "successes": 8, "errors": 2,
        "availability": .8, "error_rate": .2, "p95_ms": 125,
    }]


def test_public_trace_sanitizer_replaces_ids_and_drops_sensitive_attributes():
    raw = {"spans": [{
        "name": "POST", "offset_ms": 0, "duration_ms": 4,
        "status": "Ok", "attributes": {
            "http.route": "/v1/chat/completions", "routing.team": "private-team",
            "db.statement": "private-command", "http.target": "private-prompt",
        },
    }]}
    event = {"id": "private-request-id", "trace_id": "private-trace-id", "attempts": [
        {"provider": "ollama", "duration_ms": 5},
    ]}
    sanitized = sanitize(raw, event)
    serialized = str(sanitized)
    assert sanitized["request_id"] == "recorded-request-01"
    assert sanitized["trace_id"] == "recorded-trace-01"
    assert sanitized["spans"][0]["attributes"] == {"http.route": "/v1/chat/completions"}
    assert "private" not in serialized
    assert "private-prompt" not in serialized
