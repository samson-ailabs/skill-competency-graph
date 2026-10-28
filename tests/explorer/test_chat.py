from collections.abc import Sequence
from typing import Any
from uuid import uuid4

import pytest
from stubs import build_stub_model

from skillgraph.domain import EntityKind
from skillgraph.explorer.chat import Chat, Message
from skillgraph.queries.courses import CoursePlan
from skillgraph.queries.paths import LearningPath, PathStep
from skillgraph.queries.reports import PathReport
from skillgraph.questions.answer import Answer
from skillgraph.questions.flow import build_flow
from skillgraph.questions.request import Report, Request
from skillgraph.questions.templates import render_prompt

NAMES: dict[EntityKind, dict[str, str]] = {
    "role": {"R1": "FinTech Data Analyst", "R2": "Health Data Analyst", "R3": "Data Scientist"},
    "skill": {"K1": "Python Programming"},
}
PATH_REPORT = PathReport(
    role_id="R3",
    learner_skill_ids=(),
    path=LearningPath(
        steps=[PathStep("K1", is_gap=True, proficiency_level=None, needed_for=(), helps_before=())],
        recommendations=[],
        order_factors=("name",),
    ),
    course_plan=CoursePlan([], 0, ["K1"], [], is_optimal=True),
    names={"R3": "Data Scientist", "K1": "Python Programming"},
)


class Services:
    """Stands in for Neo4j and the answer model, and records what the chat asks of them."""

    def __init__(self, reports: Sequence[Report]) -> None:
        self.reports = reports
        self.requests: list[Request] = []
        self.questions: list[str] = []

    def run_request(self, request: Request) -> Sequence[Report]:
        self.requests.append(request)
        return self.reports

    def phrase_answer(self, question: str, _: Sequence[Report]) -> Answer:
        self.questions.append(question)
        return Answer("The answer.", "The facts.", is_fallback=False, entity_ids=("R3", "K1"))


def build_chat(services: Services, *intents: dict[str, Any]) -> Chat:
    return Chat(
        flow=build_flow(build_stub_model(*intents), None, NAMES),
        names_by_kind=NAMES,
        run_request=services.run_request,
        phrase_answer=services.phrase_answer,
    )


def test_answer_names_the_ids_of_its_facts() -> None:
    services = Services([])
    chat = build_chat(services, {"kind": "role_skills", "role": "Data Scientist"})

    reply = chat.answer(Message(conversation_id=uuid4(), text="What does a Data Scientist need?"))

    assert reply.kind == "answer"
    assert (reply.text, reply.entity_ids, reply.path) == ("The answer.", ("R3", "K1"), None)


def test_learning_path_answer_carries_the_path_to_draw() -> None:
    services = Services([PATH_REPORT])
    intent: dict[str, Any] = {
        "kind": "learning_path",
        "skills": [],
        "current_role": None,
        "role": "Data Scientist",
    }
    chat = build_chat(services, intent)

    reply = chat.answer(Message(conversation_id=uuid4(), text="How do I become a Data Scientist?"))

    assert reply.path is not None
    assert reply.path.title == "Learning path to Data Scientist"


def test_follow_up_offers_the_candidates_and_the_answer_reads_the_reply() -> None:
    services = Services([])
    chat = build_chat(services, {"kind": "role_skills", "role": "data analyst"})
    conversation_id = uuid4()

    follow_up = chat.answer(
        Message(conversation_id=conversation_id, text="What does an analyst need?")
    )
    reply = chat.answer(Message(conversation_id=conversation_id, text="health"))

    assert follow_up.kind == "follow_up"
    assert follow_up.entity_ids == ("R1", "R2")
    assert reply.kind == "answer"
    assert services.questions == [
        render_prompt(
            "follow_up",
            {
                "question": "What does an analyst need?",
                "follow_up": follow_up.text,
                "reply": "health",
            },
        )
    ]


def test_question_out_of_scope_gets_a_refusal_and_runs_no_request() -> None:
    services = Services([])
    chat = build_chat(services, {"kind": "out_of_scope"})

    reply = chat.answer(Message(conversation_id=uuid4(), text="What's the weather?"))

    assert reply.kind == "refusal"
    assert reply.text.startswith("I can answer questions about")
    assert services.requests == []


def test_question_after_a_failed_one_is_phrased_as_itself() -> None:
    services = Services([])
    # A model with no reply left fails, as a model API that is down does.
    model = build_stub_model()
    chat = Chat(
        flow=build_flow(model, None, NAMES),
        names_by_kind=NAMES,
        run_request=services.run_request,
        phrase_answer=services.phrase_answer,
    )
    conversation_id = uuid4()

    with pytest.raises(IndexError):
        chat.answer(Message(conversation_id=conversation_id, text="First question?"))

    model.replies.append({"kind": "role_skills", "role": "Data Scientist"})
    chat.answer(Message(conversation_id=conversation_id, text="Second question?"))

    assert services.questions == ["Second question?"]


def test_new_question_after_an_answer_is_phrased_as_itself() -> None:
    services = Services([])
    chat = build_chat(
        services,
        {"kind": "role_skills", "role": "Data Scientist"},
        {"kind": "role_skills", "role": "Health Data Analyst"},
    )
    conversation_id = uuid4()

    chat.answer(Message(conversation_id=conversation_id, text="First question?"))
    chat.answer(Message(conversation_id=conversation_id, text="Second question?"))

    assert services.questions == ["First question?", "Second question?"]
