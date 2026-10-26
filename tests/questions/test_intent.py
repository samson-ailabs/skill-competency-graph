from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel, SecretStr, ValidationError
from stubs import build_stub_model

from skillgraph.config import Settings
from skillgraph.questions.intent import (
    ClarificationIntent,
    CourseSuggestionIntent,
    GapAnalysisIntent,
    Intent,
    LearningPathIntent,
    OutOfScopeIntent,
    RoleSkillsIntent,
    TransferabilityIntent,
    build_parse_model,
    parse_question,
)


@pytest.mark.parametrize(
    ("reply", "intent_type"),
    [
        ({"kind": "role_skills", "role": "Data Scientist"}, RoleSkillsIntent),
        (
            {"kind": "learning_path", "skills": [], "current_role": None, "role": "Data Engineer"},
            LearningPathIntent,
        ),
        (
            {"kind": "gap_analysis", "skills": [], "current_role": "UX designer", "role": "PM"},
            GapAnalysisIntent,
        ),
        ({"kind": "course_suggestion", "skill": "GenAI"}, CourseSuggestionIntent),
        (
            {
                "kind": "transferability",
                "source_economy": "Digital",
                "target_economy": "Green",
                "both_directions": True,
            },
            TransferabilityIntent,
        ),
        ({"kind": "clarification", "reason": "missing_role", "mention": None}, ClarificationIntent),
        ({"kind": "out_of_scope"}, OutOfScopeIntent),
    ],
)
def test_reply_of_each_kind_becomes_its_intent(
    reply: dict[str, Any], intent_type: type[BaseModel]
) -> None:
    assert isinstance(parse_question(build_stub_model(reply), "any question"), intent_type)


def test_question_goes_to_the_model_after_the_system_prompt() -> None:
    model = build_stub_model({"kind": "out_of_scope"})

    parse_question(model, "What's the weather?")

    [(system_role, system_text), user_message] = model.calls[0]
    assert system_role == "system"
    assert "Copy every role and skill name exactly" in system_text
    assert user_message == ("user", "What's the weather?")


def test_economy_outside_the_three_fails() -> None:
    reply = {
        "kind": "transferability",
        "source_economy": "Blue",
        "target_economy": "Green",
        "both_directions": False,
    }

    with pytest.raises(ValidationError):
        parse_question(build_stub_model(reply), "Which Blue skills transfer to Green?")


def test_missing_key_fails_before_any_call() -> None:
    settings = Settings(
        neo4j_uri="bolt://unused", neo4j_password=SecretStr("unused"), anthropic_api_key=None
    )

    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        build_parse_model(settings)


@pytest.mark.llm
@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "What skills does a Data Scientist need?",
            RoleSkillsIntent(kind="role_skills", role="Data Scientist"),
        ),
        (
            "I know Python and SQL. What is the fastest path to becoming an AI Engineer?",
            LearningPathIntent(
                kind="learning_path",
                skills=["Python", "SQL"],
                current_role=None,
                role="AI Engineer",
            ),
        ),
        (
            "I'm a Data Engineer. What's the fastest path to Data Scientist?",
            LearningPathIntent(
                kind="learning_path",
                skills=[],
                current_role="Data Engineer",
                role="Data Scientist",
            ),
        ),
        (
            "Which skills are most transferable between the Digital and Green economies?",
            TransferabilityIntent(
                kind="transferability",
                source_economy="Digital",
                target_economy="Green",
                both_directions=True,
            ),
        ),
        (
            "I am a healthcare data analyst. What skill gaps do I have for a Sustainability "
            "Consultant role?",
            GapAnalysisIntent(
                kind="gap_analysis",
                skills=[],
                current_role="healthcare data analyst",
                role="Sustainability Consultant",
            ),
        ),
        (
            "What SkillsFuture courses should I take to learn Machine Learning?",
            CourseSuggestionIntent(kind="course_suggestion", skill="Machine Learning"),
        ),
    ],
)
def test_real_model_parses_each_kind_of_question(
    question: str, expected: Intent, api_key: Callable[[str], str]
) -> None:
    settings = Settings(
        neo4j_uri="bolt://unused",
        neo4j_password=SecretStr("unused"),
        anthropic_api_key=SecretStr(api_key("ANTHROPIC_API_KEY")),
    )

    assert parse_question(build_parse_model(settings), question) == expected
