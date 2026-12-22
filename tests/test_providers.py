import asyncio
from time import monotonic

import pytest

from gateway.providers import Completion, MockFailure, route
from gateway.app import ConcurrencyGate
from gateway.setup import configure


class GoodProvider:
    name = "ollama"
    simulated = False
    timeout = 0.1

    async def complete(self, messages, max_tokens):
        return Completion("local model reply", 4, 3)


class DownProvider:
    name = "offline"
    simulated = False
    timeout = 0.1

    async def complete(self, messages, max_tokens):
        from gateway.providers import ProviderError
        raise ProviderError("connection_error")


@pytest.mark.parametrize("failure", ["429", "503", "timeout"])
def test_failure_lab_routes_to_ollama(failure):
    attempts = []
    provider, result = asyncio.run(route(
        [MockFailure(failure), GoodProvider()], [{"role": "user", "content": "hello"}],
        32, attempts, monotonic() + 1,
    ))
    assert provider == "ollama"
    assert result.text == "local model reply"
    assert attempts[0]["simulated"] is True
    assert attempts[0]["error"] == ("timeout" if failure == "timeout" else "http_" + failure)
    assert attempts[1]["error"] is None


def test_provider_deadline_is_bounded():
    attempts = []
    start = monotonic()
    provider, result = asyncio.run(route(
        [MockFailure("timeout"), GoodProvider()], [], 8, attempts, start + 0.05,
    ))
    assert provider is None and result is None
    assert monotonic() - start < 0.15
    assert attempts[0]["error"] == "timeout"


def test_all_providers_unavailable():
    attempts = []
    provider, result = asyncio.run(route(
        [DownProvider()], [], 8, attempts, monotonic() + 0.1,
    ))
    assert provider is None and result is None
    assert attempts[0]["error"] == "connection_error"


def test_connection_error_falls_through_to_next_provider():
    attempts = []
    provider, result = asyncio.run(route(
        [DownProvider(), GoodProvider()], [], 8, attempts, monotonic() + 1,
    ))
    assert provider == "ollama"
    assert result.text == "local model reply"
    assert len(attempts) == 2
    assert attempts[0]["error"] == "connection_error"
    assert attempts[1]["error"] is None


def test_concurrent_chat_capacity_rejects_excess_work():
    async def acquire_all():
        gate = ConcurrencyGate(global_limit=10, per_team_limit=8)
        admitted = []
        try:
            first_team = [await gate.acquire("studio") for _ in range(9)]
            admitted.extend(["studio"] * sum(first_team))
            assert first_team == [True] * 8 + [False]
            second_team = [await gate.acquire("research") for _ in range(4)]
            admitted.extend(["research"] * sum(second_team))
            assert second_team == [True] * 2 + [False, False]
            assert gate.active == 10
            assert not await gate.acquire("third")
            return True
        finally:
            for team_id in admitted:
                await gate.release(team_id)

    assert asyncio.run(acquire_all())


def test_non_retryable_provider_error_does_not_fall_back():
    class PermanentFailure:
        name = "permanent"
        simulated = False
        timeout = 0.1
        async def complete(self, messages, max_tokens):
            from gateway.providers import ProviderError
            raise ProviderError("http_400", retryable=False)

    attempts = []
    provider, result = asyncio.run(route(
        [PermanentFailure(), GoodProvider()], [], 8, attempts, monotonic() + 1,
    ))
    assert provider is None and result is None
    assert len(attempts) == 1
    assert attempts[0]["error"] == "http_400"


def test_setup_creates_template_and_missing_keys_without_replacing_existing_values(tmp_path):
    template = tmp_path / ".env.example"
    target = tmp_path / ".env"
    template.write_text("GATEWAY_DEMO=1\nSTUDIO_BUDGET=100\n", encoding="utf-8")
    assert set(configure(target, template)) == {"STUDIO", "RESEARCH"}
    first = target.read_text(encoding="utf-8")
    assert "STUDIO_API_KEY=nx_" in first and "RESEARCH_API_KEY=nx_" in first
    target.write_text(first.replace("STUDIO_BUDGET=100", "STUDIO_BUDGET=200"), encoding="utf-8")
    assert configure(target, template) == []
    assert "STUDIO_BUDGET=200" in target.read_text(encoding="utf-8")
