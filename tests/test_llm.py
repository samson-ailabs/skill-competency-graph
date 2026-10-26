from collections.abc import Callable

import pytest
from langchain.chat_models import init_chat_model
from pydantic import BaseModel, SecretStr

from skillgraph.config import Settings
from skillgraph.llm import build_chat_model
from skillgraph.tuning import CHAT_MODEL


class Sum(BaseModel):
    value: int


def test_missing_key_fails_before_any_call() -> None:
    settings = Settings(
        neo4j_uri="bolt://unused", neo4j_password=SecretStr("unused"), anthropic_api_key=None
    )

    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        build_chat_model(settings, CHAT_MODEL)


@pytest.mark.llm
@pytest.mark.parametrize(
    ("llm_model", "key_name"),
    [
        ("openai:gpt-6.1-sol", "OPENAI_API_KEY"),
        ("anthropic:claude-sonnet-5-5", "ANTHROPIC_API_KEY"),
    ],
)
def test_returns_typed_output(llm_model: str, key_name: str, api_key: Callable[[str], str]) -> None:
    # The default method forces a tool call, which new Claude models reject with a 400.
    model = init_chat_model(llm_model, api_key=api_key(key_name)).with_structured_output(
        Sum, method="json_schema"
    )

    assert model.invoke("What is 2 + 2?") == Sum(value=4)
