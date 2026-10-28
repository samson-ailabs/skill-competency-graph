import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from skillgraph.domain import EntityKind, RoleRequirement
from skillgraph.queries.reports import RoleReport
from skillgraph.questions.answer import (
    is_grounded,
    phrase_answer,
    phrase_clarification,
    phrase_refusal,
)
from skillgraph.questions.request import Clarification, Refusal

NAMES = {"R1": "Data Scientist", "K1": "Python Programming", "K2": "Machine Learning"}
CATALOGUE_NAMES = frozenset([*NAMES.values(), "Deep Learning", "Machine Learning Fundamentals"])
REPORT = RoleReport(
    "R1",
    [
        RoleRequirement(role_id="R1", skill_id="K1"),
        RoleRequirement(role_id="R1", skill_id="K2", proficiency_level=3),
    ],
    NAMES,
)
NAMES_BY_KIND: dict[EntityKind, dict[str, str]] = {
    "role": {"R2": "FinTech Data Analyst", "R3": "Health Data Analyst"},
    "skill": {},
}


def model_writing(text: str) -> GenericFakeChatModel:
    return GenericFakeChatModel(messages=iter([AIMessage(content=text)]))


def test_grounded_reply_gets_the_graph_names() -> None:
    model = model_writing("[[R1]] needs [[K1]] and [[K2]].")

    answer = phrase_answer(model, "What does a data scientist need?", [REPORT], CATALOGUE_NAMES)

    assert (
        answer.text == "**Data Scientist** needs **Python Programming** and **Machine Learning**."
    )
    assert answer.facts.startswith("**Data Scientist** requires these skills:")
    assert not answer.is_fallback


@pytest.mark.parametrize(
    "reply", ["You mean the Data Scientist role, [[R1]].", "You mean the Data Scientist [[R1]]."]
)
def test_name_written_before_its_own_marker_shows_once(reply: str) -> None:
    answer = phrase_answer(model_writing(reply), "any question", [REPORT], CATALOGUE_NAMES)

    assert not answer.is_fallback
    assert answer.text == "You mean the **Data Scientist**."


def test_name_that_the_llm_formatted_is_bold_once() -> None:
    model = model_writing("**[[R1]]** needs __[[K1]]__ and _[[K2]]_.")

    answer = phrase_answer(model, "What does a data scientist need?", [REPORT], CATALOGUE_NAMES)

    assert (
        answer.text == "**Data Scientist** needs **Python Programming** and **Machine Learning**."
    )


def test_answer_names_the_ids_of_its_facts_in_the_order_of_first_mention() -> None:
    model = model_writing("[[R1]] needs two skills.")

    answer = phrase_answer(model, "What does a data scientist need?", [REPORT], CATALOGUE_NAMES)

    assert answer.entity_ids == ("R1", "K1", "K2")


@pytest.mark.parametrize(
    "reply",
    [
        "[[R1]] needs [[K7]].",
        "[[R1]] needs [[K1]] and Deep Learning.",
        "[[R1]] needs [[K1]] and deep learning.",
        "Take the Machine Learning Fundamentals course.",
    ],
)
def test_reply_that_names_another_entity_falls_back_to_the_facts(reply: str) -> None:
    answer = phrase_answer(model_writing(reply), "any question", [REPORT], CATALOGUE_NAMES)

    assert answer.is_fallback
    assert answer.facts == answer.text
    assert answer.text.splitlines() == [
        "**Data Scientist** requires these skills:",
        "- **Python Programming**",
        "- **Machine Learning** at level 3",
    ]


def test_name_of_a_fact_written_out_is_grounded() -> None:
    assert is_grounded("You need Machine Learning.", NAMES, CATALOGUE_NAMES)


def test_id_written_without_its_marker_is_not_grounded() -> None:
    assert not is_grounded("R1 needs [[K1]].", NAMES, CATALOGUE_NAMES)


def test_name_inside_a_longer_word_is_not_a_name() -> None:
    assert is_grounded("[[K1]] helps with Deep Learnings.", NAMES, CATALOGUE_NAMES)


def test_one_candidate_is_offered_alone() -> None:
    clarification = Clarification(
        reason="ambiguous_role", mention="ds", entity_kind="role", candidate_ids=("R3",)
    )

    assert phrase_clarification(clarification, NAMES_BY_KIND) == (
        'By "ds", do you mean Health Data Analyst?'
    )


def test_ambiguous_name_offers_the_candidates() -> None:
    clarification = Clarification(
        reason="ambiguous_role",
        mention="data analyst",
        entity_kind="role",
        candidate_ids=("R2", "R3"),
    )

    assert phrase_clarification(clarification, NAMES_BY_KIND) == (
        'Which role do you mean by "data analyst": FinTech Data Analyst or Health Data Analyst?'
    )


def test_too_many_candidates_ask_for_a_fuller_name() -> None:
    clarification = Clarification(
        reason="ambiguous_role",
        mention="engineer",
        entity_kind="role",
        candidate_ids=("R1", "R2", "R3", "R4"),
    )

    assert phrase_clarification(clarification, NAMES_BY_KIND) == (
        '"engineer" fits 4 roles. Please give a fuller name.'
    )


@pytest.mark.parametrize(
    ("clarification", "text"),
    [
        (
            Clarification(reason="unknown_role", mention="Nurse", entity_kind="role"),
            'I could not find a role called "Nurse". Which role do you mean?',
        ),
        (
            Clarification(reason="missing_economy"),
            "Which economy do you mean: Digital, Care or Green?",
        ),
    ],
)
def test_clarification_asks_for_the_missing_detail(clarification: Clarification, text: str) -> None:
    assert phrase_clarification(clarification, NAMES_BY_KIND) == text


def test_refusal_says_what_the_system_answers() -> None:
    assert "learning paths" in phrase_refusal(Refusal(reason="out_of_scope"))
