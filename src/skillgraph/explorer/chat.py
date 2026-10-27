"""Answers the messages of the explorer page through the natural-language layer, as `ask` does."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, ConfigDict, Field

from skillgraph.domain import EntityKind
from skillgraph.explorer.path import PathView, build_path_view
from skillgraph.queries.reports import PathReport
from skillgraph.questions.answer import Answer, phrase_clarification, phrase_refusal
from skillgraph.questions.flow import ask_question
from skillgraph.questions.request import Clarification, Refusal, Report, Request
from skillgraph.tuning import MAX_QUESTION_LENGTH


class Message(BaseModel):
    """A message from the page: a new question, or a reply to the last follow-up question."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    conversation_id: UUID
    text: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)


@dataclass(frozen=True)
class Reply:
    """What the page shows for a message, with the graph IDs that it names."""

    kind: Literal["answer", "follow_up", "refusal"]
    text: str
    entity_ids: tuple[str, ...]
    path: PathView | None


@dataclass
class Chat:
    """The conversations of the page, with the services that answer their questions."""

    flow: CompiledStateGraph[Any, Any, Any, Any]
    names_by_kind: Mapping[EntityKind, Mapping[str, str]]
    run_request: Callable[[Request], Sequence[Report]]
    phrase_answer: Callable[[str, Sequence[Report]], Answer]
    # The answer phrases the question as the learner first asked it, not a later reply.
    _questions: dict[str, str] = field(default_factory=dict, init=False)

    def answer(self, message: Message) -> Reply:
        """Returns the answer to the message, or the follow-up question that it needs."""
        conversation_id = str(message.conversation_id)
        outcome = ask_question(self.flow, conversation_id, message.text)

        # A failed question leaves nothing behind, so the next one is never phrased as it.
        question = self._questions.pop(conversation_id, message.text)
        if isinstance(outcome, Clarification):
            self._questions[conversation_id] = question
            text = phrase_clarification(outcome, self.names_by_kind)
            return Reply("follow_up", text, outcome.candidate_ids, path=None)

        if isinstance(outcome, Refusal):
            return Reply("refusal", phrase_refusal(outcome), (), path=None)

        reports = self.run_request(outcome)
        answer = self.phrase_answer(question, reports)
        return Reply("answer", answer.text, answer.entity_ids, _find_path(reports))


def _find_path(reports: Sequence[Report]) -> PathView | None:
    for report in reports:
        if isinstance(report, PathReport):
            return build_path_view(report)

    return None
