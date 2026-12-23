"""Thin wrapper over the Anthropic Messages API: one place builds every request.

Requests are streamed and cached, usage is added up for the cost estimate, and
the stop reasons that mean "do not use this output" are handled here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

DEFAULT_MODEL = "claude-opus-5-6"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 64_000

# USD per million tokens, for the estimate printed after a run.
PRICES = {
    "claude-opus-5-6": {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00},
    "claude-sonnet-5-6": {"input": 2.00, "output": 10.00, "cache_read": 0.10, "cache_write": 2.50},
}


class RefusalError(RuntimeError):
    """The model and its fallback declined the request."""


class SchemaError(RuntimeError):
    """The model could not produce output that fits the tool schema, twice."""


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    def add(self, response: Any) -> None:
        u = getattr(response, "usage", None)
        self.calls += 1
        for name in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            setattr(self, name, getattr(self, name) + (getattr(u, name, 0) or 0))

    def cost_usd(self, model: str) -> float | None:
        p = PRICES.get(model)
        if not p:
            return None
        return round((self.input_tokens * p["input"] + self.output_tokens * p["output"]
                      + self.cache_read_input_tokens * p["cache_read"]
                      + self.cache_creation_input_tokens * p["cache_write"]) / 1e6, 4)


class LLM:
    def __init__(self, client: Any = None, model: str = DEFAULT_MODEL, effort: str = "high", fallbacks: bool = True):
        if client is None:
            import anthropic

            client = anthropic.Anthropic(max_retries=4)  # ANTHROPIC_API_KEY or `ant auth login`
        self.client, self.model, self.effort, self.fallbacks = client, model, effort, fallbacks
        self.usage = Usage()

    def create(self, *, system: str, messages: list, tools: list, label: str = "") -> Any:
        kwargs: dict = {
            "model": self.model, "max_tokens": MAX_TOKENS, "system": system, "messages": messages, "tools": tools,
            "output_config": {"effort": self.effort}, "cache_control": {"type": "ephemeral"},
        }
        api = self.client.messages
        if self.fallbacks:  # a declined request is re-run on a fallback model inside the same call
            api = self.client.beta.messages
            kwargs |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        for _ in range(2):
            with api.stream(**kwargs) as stream:
                response = stream.get_final_message()
            self.usage.add(response)
            if response.stop_reason == "refusal":
                category = getattr(getattr(response, "stop_details", None), "category", None)
                raise RefusalError(f"{label}: request declined ({category})")
            if response.stop_reason != "schema_enforcement_failed":
                return response
        raise SchemaError(f"{label}: output did not fit the tool schema after a retry")
