"""Builds the chat models and validates each reply against a pydantic schema."""

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from pydantic import BaseModel

from skillgraph.config import Settings


def build_chat_model(settings: Settings, model_name: str) -> BaseChatModel:
    """Returns the Anthropic chat model with this name.

    Raises:
        ValueError: No Anthropic API key is set.
    """
    if settings.anthropic_api_key is None:
        raise ValueError("ANTHROPIC_API_KEY is not set; the chat models need it")

    return init_chat_model(model_name, api_key=settings.anthropic_api_key.get_secret_value())


def ask_chat_model[Reply: BaseModel](
    model: BaseChatModel, schema: type[Reply], messages: LanguageModelInput
) -> Reply:
    """Returns the model's reply to the messages, validated against the schema.

    Raises:
        TypeError: The structured output is not an instance of the schema.
    """
    parser = model.with_structured_output(schema, method="json_schema")
    reply = parser.invoke(messages)
    if not isinstance(reply, schema):
        raise TypeError(f"structured output returned {type(reply).__name__}")

    return reply
