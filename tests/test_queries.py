from collections.abc import Callable, Collection
from pathlib import Path

import pytest
from neo4j import Driver

from skillgraph.fetch import fetch_role_requirements
from skillgraph.ingest import write_graph
from skillgraph.queries import (
    analyse_gaps,
    analyse_transfer,
    list_role_skills,
    plan_learning_path,
    suggest_courses,
)
from skillgraph.sources.skillsfuture_json import build_graph, load_file

pytestmark = pytest.mark.neo4j

DATA_SCIENTIST = "ROL-01"
HEALTH_DATA_ANALYST = "ROL-13"
SUSTAINABILITY_CONSULTANT = "ROL-16"
AI_ENGINEER = "ROL-02"
MACHINE_LEARNING = "SKL-04"


@pytest.fixture
def sample_database(empty_database: Driver, dataset_path: Path) -> Driver:
    write_graph(empty_database, build_graph(load_file(dataset_path)))
    return empty_database


def test_role_report_names_every_required_skill(sample_database: Driver) -> None:
    report = list_role_skills(sample_database, DATA_SCIENTIST)

    assert report.names[DATA_SCIENTIST] == "Data Scientist"
    assert sorted(report.names[requirement.skill_id] for requirement in report.requirements) == [
        "Data Analytics",
        "Data Visualisation",
        "Machine Learning",
        "Python Programming",
        "SQL & Database Management",
        "Statistical Analysis",
    ]


def test_gaps_from_a_role_profile_come_with_their_courses(sample_database: Driver) -> None:
    requirements = fetch_role_requirements(sample_database, HEALTH_DATA_ANALYST)
    profile = [requirement.skill_id for requirement in requirements]

    report = analyse_gaps(sample_database, profile, SUSTAINABILITY_CONSULTANT)

    courses_by_name = {
        report.names[gap_id]: [report.names[course.id] for course in courses]
        for gap_id, courses in report.courses_by_gap.items()
    }
    assert courses_by_name["Sustainability Management"] == ["Sustainability Strategy for Leaders"]
    assert courses_by_name["Sustainable Engineering"] == []


def test_suggests_the_courses_for_a_skill(sample_database: Driver) -> None:
    courses = suggest_courses(sample_database, MACHINE_LEARNING)

    assert [course.name for course in courses] == ["Machine Learning Fundamentals"]


@pytest.mark.parametrize("answer", [analyse_gaps, plan_learning_path])
def test_unknown_learner_skill_fails(
    sample_database: Driver, answer: Callable[[Driver, Collection[str], str], object]
) -> None:
    with pytest.raises(LookupError, match="SKL-99"):
        answer(sample_database, ["SKL-99"], SUSTAINABILITY_CONSULTANT)


def test_path_report_names_every_step_and_course(sample_database: Driver) -> None:
    report = plan_learning_path(sample_database, ["SKL-01", "SKL-03"], AI_ENGINEER)

    report_ids = {step.skill_id for step in report.path.steps}
    report_ids |= {plan_course.course.id for plan_course in report.course_plan.courses}

    assert report.path.steps
    assert report_ids <= report.names.keys()


def test_transfer_report_names_its_evidence(sample_database: Driver) -> None:
    report = analyse_transfer(sample_database, "Green", "Digital")

    transfer = report.analysis.transfers[0]
    assert report.names[transfer.skill_id] == "ESG Reporting"
    assert [report.names[track_id] for track_id in transfer.track_ids] == ["FinTech & Analytics"]
