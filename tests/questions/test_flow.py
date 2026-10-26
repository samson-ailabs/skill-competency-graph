from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest
from pydantic import SecretStr
from stubs import StubModel, build_stub_client, build_stub_model

from skillgraph.config import Settings
from skillgraph.domain import EntityKind
from skillgraph.llm import build_chat_model
from skillgraph.questions.flow import ask_question, build_flow
from skillgraph.questions.request import (
    Clarification,
    GapAnalysisRequest,
    LearningPathRequest,
    Refusal,
    RoleSkillsRequest,
    TransferabilityRequest,
)
from skillgraph.questions.resolve import NO_MATCH, build_decision_client
from skillgraph.tuning import CHAT_MODEL

NAMES: dict[EntityKind, dict[str, str]] = {
    "role": {
        "R1": "Full-Stack Developer",
        "R2": "FinTech Data Analyst",
        "R3": "Health Data Analyst",
        "R4": "Data Scientist",
    },
    "skill": {"K1": "Python Programming", "K2": "SQL & Database Management"},
}
ROLE_SKILLS_OF_DATA_ANALYST = {"kind": "role_skills", "role": "data analyst"}
MISSING_ROLE = {"kind": "clarification", "reason": "missing_role", "mention": None}


def converse(model: StubModel, *messages: str) -> list[Any]:
    flow = build_flow(model, None, NAMES)
    conversation_id = str(uuid4())
    return [ask_question(flow, conversation_id, message) for message in messages]


def test_clear_question_gives_its_request() -> None:
    model = build_stub_model(
        {
            "kind": "learning_path",
            "skills": ["python programming"],
            "current_role": "Full-Stack Developer",
            "role": "Data Scientist",
        }
    )

    outcomes = converse(model, "I'm a Full-Stack Developer who knows Python Programming...")

    assert outcomes == [LearningPathRequest(skill_ids=("K1",), current_role_id="R1", role_id="R4")]


def test_reply_to_an_ambiguous_name_picks_a_candidate_without_parsing_again() -> None:
    model = build_stub_model(ROLE_SKILLS_OF_DATA_ANALYST)

    outcomes = converse(model, "What does a data analyst need?", "Health Data Analyst")

    assert outcomes == [
        Clarification(
            reason="ambiguous_role",
            mention="data analyst",
            entity_kind="role",
            candidate_ids=("R2", "R3"),
        ),
        RoleSkillsRequest(role_id="R3"),
    ]
    assert len(model.calls) == 1


def test_names_resolved_before_a_clarification_are_not_asked_about_again() -> None:
    requests: list[dict[str, Any]] = []
    client = build_stub_client({"mention_0": {"K1": 0.97, NO_MATCH: 0.03}}, requests)
    model = build_stub_model(
        {
            "kind": "learning_path",
            "skills": ["pyhton"],
            "current_role": None,
            "role": "data analyst",
        }
    )
    flow = build_flow(model, client, NAMES)

    ask_question(flow, "one", "I know pyhton. How do I become a data analyst?")
    request = ask_question(flow, "one", "health")

    assert request == LearningPathRequest(skill_ids=("K1",), role_id="R3")
    assert len(requests) == 1


def test_reply_to_a_missing_detail_is_parsed_with_the_question() -> None:
    model = build_stub_model(MISSING_ROLE, {"kind": "role_skills", "role": "Data Scientist"})

    outcomes = converse(model, "What should I learn?", "I want to be a data scientist")

    assert outcomes == [Clarification(reason="missing_role"), RoleSkillsRequest(role_id="R4")]
    [_, (_, follow_up)] = model.calls[1]
    assert "What should I learn?" in follow_up
    assert "I want to be a data scientist" in follow_up


def test_reply_that_picks_no_candidate_is_parsed_with_the_question() -> None:
    model = build_stub_model(
        ROLE_SKILLS_OF_DATA_ANALYST, {"kind": "role_skills", "role": "Data Scientist"}
    )

    outcomes = converse(model, "What does a data analyst need?", "neither, a data scientist")

    assert outcomes[-1] == RoleSkillsRequest(role_id="R4")
    [_, (_, follow_up)] = model.calls[1]
    assert "neither, a data scientist" in follow_up


def test_too_many_clarifications_end_in_not_understood() -> None:
    model = build_stub_model(MISSING_ROLE, MISSING_ROLE, MISSING_ROLE)

    outcomes = converse(model, "What should I learn?", "dunno", "no idea")

    assert outcomes[-1] == Refusal(reason="not_understood")


def test_new_question_after_an_answer_starts_over() -> None:
    model = build_stub_model(
        {"kind": "role_skills", "role": "Data Scientist"}, {"kind": "out_of_scope"}
    )

    outcomes = converse(model, "Skills of a Data Scientist?", "What's the weather?")

    assert outcomes == [RoleSkillsRequest(role_id="R4"), Refusal(reason="out_of_scope")]


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        ({"kind": "out_of_scope"}, Refusal(reason="out_of_scope")),
        (
            {"kind": "clarification", "reason": "unknown_economy", "mention": "space"},
            Clarification(reason="unknown_economy", mention="space"),
        ),
        (
            {"kind": "role_skills", "role": "Nurse"},
            Clarification(reason="unknown_role", mention="Nurse", entity_kind="role"),
        ),
        (
            {
                "kind": "transferability",
                "source_economy": "Digital",
                "target_economy": "Digital",
                "both_directions": False,
            },
            Clarification(reason="same_economy", mention="Digital"),
        ),
        (
            {
                "kind": "transferability",
                "source_economy": "Green",
                "target_economy": "Digital",
                "both_directions": True,
            },
            TransferabilityRequest(directions=(("Digital", "Green"), ("Green", "Digital"))),
        ),
        (
            {
                "kind": "gap_analysis",
                "skills": ["SQL & Database Management", "sql & database management"],
                "current_role": "Full-Stack Developer",
                "role": "Data Scientist",
            },
            GapAnalysisRequest(skill_ids=("K2",), current_role_id="R1", role_id="R4"),
        ),
    ],
)
def test_intent_becomes_its_outcome(reply: dict[str, Any], outcome: Any) -> None:
    assert converse(build_stub_model(reply), "any question") == [outcome]


@pytest.mark.llm
def test_learner_answers_a_clarification_in_their_own_words(
    api_key: Callable[[str], str],
) -> None:
    settings = Settings(
        neo4j_uri="bolt://unused",
        neo4j_password=SecretStr("unused"),
        anthropic_api_key=SecretStr(api_key("ANTHROPIC_API_KEY")),
        typesafe_api_key=SecretStr(api_key("TYPESAFE_API_KEY")),
    )
    chat_model = build_chat_model(settings, CHAT_MODEL)
    flow = build_flow(chat_model, build_decision_client(settings), NAMES)
    conversation_id = str(uuid4())

    clarification = ask_question(flow, conversation_id, "What skills does a data analyst need?")
    request = ask_question(flow, conversation_id, "the healthcare one")

    assert isinstance(clarification, Clarification)
    assert clarification.reason == "ambiguous_role"
    assert request == RoleSkillsRequest(role_id="R3")
