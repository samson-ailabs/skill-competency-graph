"""Asks a judge model which names in an answer its facts do not hold (ADR-0012)."""

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, ConfigDict, Field

from skillgraph.llm import ask_chat_model
from skillgraph.questions.answer import Answer
from skillgraph.questions.templates import render_prompt


class _Judgement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    names_outside_facts: list[str] = Field(
        description="Each entity name in the answer that the facts do not hold; empty if none."
    )


def find_names_outside_facts(model: BaseChatModel, answer: Answer) -> list[str]:
    """Returns the entity names in the answer that its facts do not hold, as the judge sees them."""
    prompt = render_prompt("judge_answer", {"facts": answer.facts, "answer": answer.text})
    judgement = ask_chat_model(model, _Judgement, [("user", prompt)])
    return judgement.names_outside_facts
