import pytest
from langchain_core.messages.ai import UsageMetadata

from skillgraph.evaluation.cost import price_usage


def build_usage(input_tokens: int, output_tokens: int, **details: int) -> UsageMetadata:
    return UsageMetadata(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        input_token_details=details,  # type: ignore[typeddict-item]
    )


@pytest.mark.parametrize(
    ("usage_by_model", "cost"),
    [
        ({"claude-haiku-5-5": build_usage(1_000_000, 0)}, 0.10),
        ({"claude-haiku-5-5": build_usage(0, 1_000_000)}, 0.50),
        ({"claude-haiku-5-5": build_usage(1_000_000, 0, cache_read=1_000_000)}, 0.01),
        (
            {"claude-haiku-5-5": build_usage(1_000_000, 0, ephemeral_5m_input_tokens=1_000_000)},
            0.125,
        ),
        (
            {
                "claude-haiku-5-5": build_usage(1_000_000, 0),
                "claude-sonnet-5-5": build_usage(1_000_000, 0),
            },
            2.10,
        ),
    ],
    ids=["input", "output", "cache read", "cache write", "two models"],
)
def test_usage_costs_its_tokens_at_the_model_prices(
    usage_by_model: dict[str, UsageMetadata], cost: float
) -> None:
    assert price_usage(usage_by_model) == pytest.approx(cost)


def test_model_without_a_price_fails() -> None:
    with pytest.raises(ValueError, match="no price"):
        price_usage({"claude-unknown": build_usage(1, 1)})
