import asyncio
from dataclasses import dataclass
from time import monotonic
from typing import Protocol

import httpx
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode


@dataclass
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str = "stop"
    model_load_ms: float | None = None
    prompt_eval_ms: float | None = None
    generation_ms: float | None = None

    @property
    def usage(self):
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
        }


class ProviderError(Exception):
    def __init__(self, code, *, retryable=True, uncertain=False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.uncertain = uncertain


class Provider(Protocol):
    name: str
    simulated: bool
    timeout: float

    async def complete(self, messages: list[dict], max_tokens: int) -> Completion: ...


class Ollama:
    name = "ollama"
    simulated = False
    timeout = 29.0
    context = 2048

    def __init__(self, client, model):
        self.client = client
        self.model = model

    async def health(self):
        try:
            response = await self.client.get("/api/tags", timeout=1.5)
            response.raise_for_status()
            return any(item.get("name") == self.model for item in response.json()["models"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return False

    async def complete(self, messages, max_tokens):
        try:
            response = await self.client.post("/api/chat", json={
                "model": self.model, "messages": messages, "stream": False,
                "options": {"num_ctx": self.context, "num_predict": max_tokens},
            })
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProviderError("connection_error") from exc
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout", uncertain=True) from exc
        except httpx.TransportError as exc:
            raise ProviderError("transport_error", uncertain=True) from exc
        if response.status_code >= 400:
            raise ProviderError(
                f"http_{response.status_code}",
                retryable=response.status_code == 429 or response.status_code >= 500,
                uncertain=response.status_code >= 500,
            )
        try:
            data = response.json()
            prompt = data["prompt_eval_count"]
            generated = data["eval_count"]
            content = data["message"]["content"]
            if (
                type(prompt) is not int or type(generated) is not int
                or not 0 <= prompt <= self.context
                or not 0 <= generated <= max_tokens
                or not isinstance(content, str)
                or data.get("done") is not True
            ):
                raise ValueError("Invalid Ollama completion")
            def duration_ms(field):
                value = data.get(field)
                return value / 1_000_000 if type(value) is int and value >= 0 else None

            return Completion(
                content, prompt, generated,
                "length" if data.get("done_reason") == "length" else "stop",
                duration_ms("load_duration"), duration_ms("prompt_eval_duration"),
                duration_ms("eval_duration"),
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise ProviderError("invalid_response", uncertain=True) from exc


class MockFailure:
    name = "mock"
    simulated = True
    timeout = 0.65

    def __init__(self, failure):
        self.failure = failure

    async def complete(self, messages, max_tokens):
        if self.failure == "timeout":
            await asyncio.sleep(2)
        raise ProviderError(f"http_{self.failure}")


async def route(providers, messages, max_tokens, attempts, deadline):
    tracer = trace.get_tracer("routing.providers")
    for provider in providers:
        start = monotonic()
        remaining = deadline - start
        if remaining <= 0:
            break
        attempt = {"provider": provider.name, "simulated": provider.simulated}
        with tracer.start_as_current_span(f"provider.{provider.name}") as span:
            span.set_attribute("routing.provider", provider.name)
            span.set_attribute("routing.simulated", provider.simulated)
            try:
                async with asyncio.timeout(min(remaining, provider.timeout)):
                    result = await provider.complete(messages, max_tokens)
            except TimeoutError:
                error = ProviderError("timeout", uncertain=not provider.simulated and provider.name == "ollama")
            except ProviderError as exc:
                error = exc
            else:
                span.set_attribute("routing.provider.outcome", "success")
                attempts.append({**attempt, "error": None, "duration_ms": round((monotonic() - start) * 1000, 1)})
                return provider.name, result
            span.set_attribute("routing.provider.outcome", "error")
            span.set_attribute("routing.provider.error", error.code)
            span.set_status(Status(StatusCode.ERROR, error.code))
        attempts.append({
            **attempt, "error": error.code, "uncertain": error.uncertain,
            "duration_ms": round((monotonic() - start) * 1000, 1),
        })
        if not error.retryable:
            break
    return None, None
