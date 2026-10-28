from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest
from pydantic import SecretStr
from stubs import StubModel, build_sequence_client, build_stub_client, build_stub_model

from skillgraph.config import Settings
from skillgraph.domain import EntityKind
from skillgraph.llm import build_chat_model
from skillgraph.questions.flow import ask_question, build_flow, get_question_with_replies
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
        "R5": "AI / Machine Learning Engineer",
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


@pytest.mark.parametrize(
    ("reply", "intents"),
    [
        ("health", [ROLE_SKILLS_OF_DATA_ANALYST]),
        (
            "neither, a data scientist",
            [ROLE_SKILLS_OF_DATA_ANALYST, {"kind": "role_skills", "role": "Data Scientist"}],
        ),
    ],
    ids=["reply picks a candidate", "reply is parsed again"],
)
def test_question_with_replies_ends_with_the_reply(
    reply: str, intents: list[dict[str, Any]]
) -> None:
    flow = build_flow(build_stub_model(*intents), None, NAMES)

    ask_question(flow, "one", "What does a data analyst need?")
    ask_question(flow, "one", reply)

    question_with_replies = get_question_with_replies(flow, "one")
    assert question_with_replies.startswith("What does a data analyst need?")
    assert question_with_replies.endswith(reply)


def test_new_question_starts_question_with_replies_over() -> None:
    model = build_stub_model(
        ROLE_SKILLS_OF_DATA_ANALYST, {"kind": "role_skills", "role": "Data Scientist"}
    )
    flow = build_flow(model, None, NAMES)

    ask_question(flow, "one", "What does a data analyst need?")
    ask_question(flow, "one", "health")
    ask_question(flow, "one", "What does a Data Scientist need?")

    assert get_question_with_replies(flow, "one") == "What does a Data Scientist need?"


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
    assert "FinTech Data Analyst or Health Data Analyst" in follow_up


def test_replies_that_pick_a_candidate_do_not_count_to_the_limit() -> None:
    model = build_stub_model(
        {
            "kind": "learning_path",
            "skills": ["Python", "SQL"],
            "current_role": None,
            "role": "AI Engineer",
        }
    )
    question = "I know Python and SQL. What's the fastest path to becoming an AI Engineer?"

    outcomes = converse(model, question, "yes", "yes", "yes")

    assert outcomes[-1] == LearningPathRequest(skill_ids=("K1", "K2"), role_id="R5")
    assert len(model.calls) == 1


def test_reply_parsed_again_with_the_follow_up_question_can_settle_names() -> None:
    def learning_path(skills: list[str], role: str) -> dict[str, Any]:
        return {"kind": "learning_path", "skills": skills, "current_role": None, "role": role}

    model = build_stub_model(
        learning_path(["Python", "SQL"], "AI Engineer"),
        learning_path(["Python", "SQL"], "AI / Machine Learning Engineer"),
        learning_path(["Python Programming", "SQL"], "AI / Machine Learning Engineer"),
        learning_path(
            ["Python Programming", "SQL & Database Management"], "AI / Machine Learning Engineer"
        ),
    )
    replies = ["exactly", "exactly", "exactly"]

    outcomes = converse(model, "I know Python and SQL. Path to AI Engineer?", *replies)

    assert outcomes[-1] == LearningPathRequest(skill_ids=("K1", "K2"), role_id="R5")


@pytest.mark.parametrize(
    ("intents", "refusal"),
    [
        ([MISSING_ROLE, MISSING_ROLE, MISSING_ROLE], Refusal(reason="not_understood")),
        (
            [{"kind": "role_skills", "role": name} for name in ("zzz", "qqq", "www")],
            Refusal(reason="not_found"),
        ),
        (
            [
                {"kind": "learning_path", "skills": [skill], "current_role": None, "role": "zzz"}
                for skill in ("Python Programming", "python programming", "PYTHON PROGRAMMING")
            ],
            Refusal(reason="not_found"),
        ),
    ],
    ids=["same clarification", "new unknown name each time", "matched name worded anew"],
)
def test_too_many_unsettled_replies_end_the_conversation(
    intents: list[dict[str, Any]], refusal: Refusal
) -> None:
    model = build_stub_model(*intents)

    outcomes = converse(model, "What should I learn?", "dunno", "no idea")

    assert outcomes[-1] == refusal


def test_rejected_candidate_is_not_offered_again() -> None:
    model = build_stub_model(*[{"kind": "role_skills", "role": "AI Engineer"}] * 2)

    outcomes = converse(model, "What does an AI Engineer need?", "no")

    assert outcomes == [
        Clarification(
            reason="ambiguous_role",
            mention="AI Engineer",
            entity_kind="role",
            candidate_ids=("R5",),
        ),
        Clarification(reason="unknown_role", mention="AI Engineer", entity_kind="role"),
    ]


def test_rejection_holds_when_the_llm_changes_the_case_of_the_name() -> None:
    model = build_stub_model(
        {"kind": "role_skills", "role": "AI Engineer"},
        {"kind": "role_skills", "role": "ai engineer"},
    )

    outcomes = converse(model, "What does an AI Engineer need?", "no")

    assert outcomes[-1] == Clarification(
        reason="unknown_role", mention="ai engineer", entity_kind="role"
    )


def test_rejection_does_not_count_to_the_limit() -> None:
    model = build_stub_model(
        *[{"kind": "role_skills", "role": "AI Engineer"}] * 2,
        {"kind": "role_skills", "role": "AI fullstack engineer"},
    )

    outcomes = converse(model, "What does an AI Engineer need?", "no", "AI fullstack engineer")

    assert outcomes[-1] == Clarification(
        reason="unknown_role", mention="AI fullstack engineer", entity_kind="role"
    )


def test_model_match_that_the_learner_rejected_is_not_taken() -> None:
    # The model is unsure first, then sure of the candidate that the learner turned down.
    client = build_sequence_client(
        [
            {"mention_0": {"R5": 0.5, NO_MATCH: 0.5}},
            {"mention_0": {"R5": 0.97, NO_MATCH: 0.03}},
        ]
    )
    model = build_stub_model(*[{"kind": "role_skills", "role": "AI Engineer"}] * 2)
    flow = build_flow(model, client, NAMES)

    ask_question(flow, "one", "What does an AI Engineer need?")
    outcome = ask_question(flow, "one", "no")

    assert outcome == Clarification(
        reason="unknown_role", mention="AI Engineer", entity_kind="role"
    )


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
