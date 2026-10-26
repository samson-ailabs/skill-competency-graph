"""Prices the token usage of model calls."""

from collections.abc import Mapping
from typing import cast

from langchain_core.messages.ai import UsageMetadata

# USD per million input and output tokens, from the provider's price list.
_PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00)}
# Cache reads and five-minute cache writes cost these shares of the input price.
_CACHE_READ_SHARE = 0.1
_CACHE_WRITE_SHARE = 1.25


def price_usage(usage_by_model: Mapping[str, UsageMetadata]) -> float:
    """Returns the cost in USD of the token usage of each model."""
    cost = 0.0
    for model, usage in usage_by_model.items():
        if model not in _PRICES:
            raise ValueError(f"no price for model {model}; add it to the price list")

        input_price, output_price = _PRICES[model]

        # langchain-anthropic reports cache writes by their lifetime, not as cache_creation.
        token_details = cast("dict[str, int]", usage.get("input_token_details", {}))
        cache_reads = token_details.get("cache_read", 0)
        cache_writes = token_details.get("ephemeral_5m_input_tokens", 0)
        plain_input_tokens = usage["input_tokens"] - cache_reads - cache_writes

        input_cost = input_price * (
            plain_input_tokens + cache_reads * _CACHE_READ_SHARE + cache_writes * _CACHE_WRITE_SHARE
        )
        output_cost = output_price * usage["output_tokens"]
        cost += (input_cost + output_cost) / 1_000_000

    return cost
