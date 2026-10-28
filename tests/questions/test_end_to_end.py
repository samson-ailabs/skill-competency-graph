from collections.abc import Callable
from uuid import uuid4

import pytest
from neo4j import Driver
from pydantic import SecretStr

from skillgraph.config import Settings
from skillgraph.database.fetch import fetch_catalogue_names, fetch_entity_names
from skillgraph.llm import build_chat_model
from skillgraph.queries.reports import PathReport, RoleReport, TransferReport
from skillgraph.questions.answer import phrase_answer
from skillgraph.questions.flow import ask_question, build_flow
from skillgraph.questions.request import Clarification, Refusal, Report, run_request
from skillgraph.questions.resolve import build_decision_client
from skillgraph.tuning import CHAT_MODEL

pytestmark = [pytest.mark.neo4j, pytest.mark.llm]


@pytest.fixture
def settings(api_key: Callable[[str], str]) -> Settings:
    return Settings(
        anthropic_api_key=SecretStr(api_key("ANTHROPIC_API_KEY")),
        typesafe_api_key=SecretStr(api_key("TYPESAFE_API_KEY")),
    )


@pytest.fixture
def run_question(sample_database: Driver, settings: Settings) -> Callable[[str], list[Report]]:
    flow = build_flow(
        build_chat_model(settings, CHAT_MODEL),
        build_decision_client(settings),
        fetch_entity_names(sample_database),
    )

    def run(question: str) -> list[Report]:
        outcome = ask_question(flow, str(uuid4()), question)
        if isinstance(outcome, Clarification | Refusal):
            pytest.fail(f"expected a request, got {outcome}")

        return run_request(sample_database, outcome)

    return run


def test_role_question_lists_the_skills_of_the_role(
    run_question: Callable[[str], list[Report]],
) -> None:
    [report] = run_question("What skills do I need to become a Data Scientist?")

    assert isinstance(report, RoleReport)
    assert "Machine Learning" in {
        report.names[requirement.skill_id] for requirement in report.requirements
    }


def test_path_question_skips_the_skills_the_learner_has(
    run_question: Callable[[str], list[Report]],
) -> None:
    [report] = run_question("I know Python and SQL. What's the fastest path to AI Engineer?")

    assert isinstance(report, PathReport)
    step_names = [report.names[step.skill_id] for step in report.path.steps]
    assert "Machine Learning" in step_names
    assert "Python Programming" not in step_names


def test_transferability_question_ranks_the_skills_of_the_source_economy(
    run_question: Callable[[str], list[Report]],
) -> None:
    [report] = run_question("Which Green skills are most transferable to Digital?")

    assert isinstance(report, TransferReport)
    assert report.names[report.analysis.transfers[0].skill_id] == "ESG Reporting"


@pytest.mark.parametrize(
    "question",
    [
        "What skills do I need to become a Data Scientist?",
        "I know Python and SQL. What's the fastest path to AI Engineer?",
        "Which Green skills are most transferable to Digital?",
    ],
)
def test_answer_to_a_template_question_passes_the_grounding_check(
    question: str,
    run_question: Callable[[str], list[Report]],
    sample_database: Driver,
    settings: Settings,
) -> None:
    answer = phrase_answer(
        build_chat_model(settings, CHAT_MODEL),
        question,
        run_question(question),
        fetch_catalogue_names(sample_database),
    )

    assert not answer.is_fallback


# Role facts hold no prerequisites, so the answer has no ground to name one or an order.
def test_answer_draws_no_conclusion_from_what_the_facts_leave_out(
    run_question: Callable[[str], list[Report]],
    sample_database: Driver,
    settings: Settings,
) -> None:
    question = "What skills do I need to become a Data Scientist?"

    answer = phrase_answer(
        build_chat_model(settings, CHAT_MODEL),
        question,
        run_question(question),
        fetch_catalogue_names(sample_database),
    )

    assert "any order" not in answer.text.lower()
    assert "prerequisite" not in answer.text.lower()
