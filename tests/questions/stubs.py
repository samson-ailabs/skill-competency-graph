from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel


class StubModel(GenericFakeChatModel):
    """A chat model whose structured output is the next reply from a fixed list."""

    replies: list[dict[str, Any]]
    calls: list[Any]

    def with_structured_output(  # type: ignore[override]
        self, schema: type[BaseModel], **_: Any
    ) -> Runnable[Any, BaseModel]:
        def answer(messages: Any) -> BaseModel:
            self.calls.append(messages)
            return schema.model_validate({"intent": self.replies.pop(0)})

        return RunnableLambda(answer)


def build_stub_model(*replies: dict[str, Any]) -> StubModel:
    return StubModel(messages=iter([]), replies=list(replies), calls=[])
