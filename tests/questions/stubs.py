import json
from typing import Any

import httpx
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


def build_stub_client(
    probabilities_by_name: dict[str, dict[str, float]], requests: list[dict[str, Any]]
) -> httpx.Client:
    """Returns a decision model client that gives the same probabilities to every request."""

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        answers = {
            name: {"type": "choice", "probabilities": probabilities}
            for name, probabilities in probabilities_by_name.items()
        }
        return httpx.Response(200, json={"answers": answers})

    return httpx.Client(base_url="https://jev.test", transport=httpx.MockTransport(answer))
