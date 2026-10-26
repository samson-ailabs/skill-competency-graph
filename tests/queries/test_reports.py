from collections.abc import Callable, Collection
from pathlib import Path

import pytest
from neo4j import Driver

from skillgraph.database.fetch import fetch_prerequisites, fetch_role_requirements
from skillgraph.database.ingest import write_graph
from skillgraph.domain import LearnerProfile
from skillgraph.queries.reports import (
    analyse_gaps,
    analyse_transfer,
    list_role_skills,
    plan_learning_path,
    suggest_courses,
)
from skillgraph.sources.skillsfuture_json import build_graph, build_learner_profiles, load_file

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


@pytest.fixture
def learner_profiles(dataset_path: Path) -> dict[str, LearnerProfile]:
    file = load_file(dataset_path)
    return {profile.id: profile for profile in build_learner_profiles(file, build_graph(file))}


def test_gaps_from_a_role_profile_come_with_their_courses(sample_database: Driver) -> None:
    requirements = fetch_role_requirements(sample_database, HEALTH_DATA_ANALYST)
    learner_skill_ids = [requirement.skill_id for requirement in requirements]

    report = analyse_gaps(sample_database, learner_skill_ids, SUSTAINABILITY_CONSULTANT)

    courses_by_name = {
        report.names[gap_id]: [report.names[course.id] for course in courses]
        for gap_id, courses in report.courses_by_gap.items()
    }
    assert courses_by_name["Sustainability Management"] == ["Sustainability Strategy for Leaders"]
    assert courses_by_name["Sustainable Engineering"] == []


def test_suggests_the_courses_for_a_skill(sample_database: Driver) -> None:
    courses = suggest_courses(sample_database, MACHINE_LEARNING)

    assert [course.name for course in courses] == ["Machine Learning Fundamentals"]


@pytest.mark.parametrize(
    ("profile_id", "total_hours", "skill_names_without_course"),
    [
        ("LP-01", 108, []),
        # Not 172: an Intermediate skill takes a course at its level when one exists (ADR-0006).
        ("LP-02", 188, []),
        ("LP-03", 40, ["Sustainable Engineering"]),
    ],
)
def test_sample_learner_gets_the_cheapest_course_plan(
    sample_database: Driver,
    learner_profiles: dict[str, LearnerProfile],
    profile_id: str,
    total_hours: int,
    skill_names_without_course: list[str],
) -> None:
    profile = learner_profiles[profile_id]

    report = plan_learning_path(sample_database, profile.skill_ids, profile.target_role_id)

    plan = report.course_plan
    names_without_course = [report.names[skill_id] for skill_id in plan.skill_ids_without_course]
    assert plan.total_hours == total_hours
    assert names_without_course == skill_names_without_course


@pytest.mark.parametrize("profile_id", ["LP-01", "LP-02", "LP-03"])
def test_sample_learner_path_puts_each_hard_prerequisite_first(
    sample_database: Driver, learner_profiles: dict[str, LearnerProfile], profile_id: str
) -> None:
    profile = learner_profiles[profile_id]

    report = plan_learning_path(sample_database, profile.skill_ids, profile.target_role_id)

    step_index_by_skill = {step.skill_id: index for index, step in enumerate(report.path.steps)}
    hard_prerequisites = [
        edge
        for edge in fetch_prerequisites(sample_database, list(step_index_by_skill))
        if edge.strength == "hard" and edge.prerequisite_id in step_index_by_skill
    ]
    assert hard_prerequisites
    for edge in hard_prerequisites:
        assert step_index_by_skill[edge.prerequisite_id] < step_index_by_skill[edge.skill_id]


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


def test_learner_with_every_required_skill_has_nothing_to_learn(sample_database: Driver) -> None:
    requirements = fetch_role_requirements(sample_database, AI_ENGINEER)
    learner_skill_ids = [requirement.skill_id for requirement in requirements]

    path_report = plan_learning_path(sample_database, learner_skill_ids, AI_ENGINEER)
    gap_report = analyse_gaps(sample_database, learner_skill_ids, AI_ENGINEER)

    assert path_report.path.steps == []
    assert path_report.course_plan.courses == []
    assert gap_report.analysis.gaps == []


@pytest.mark.parametrize("answer", [analyse_gaps, plan_learning_path])
@pytest.mark.parametrize(
    ("learner_skill_ids", "role_id", "unknown_id"),
    [(["SKL-99"], SUSTAINABILITY_CONSULTANT, "SKL-99"), (["SKL-01"], "ROL-99", "ROL-99")],
)
def test_unknown_id_fails(
    sample_database: Driver,
    answer: Callable[[Driver, Collection[str], str], object],
    learner_skill_ids: list[str],
    role_id: str,
    unknown_id: str,
) -> None:
    with pytest.raises(LookupError, match=unknown_id):
        answer(sample_database, learner_skill_ids, role_id)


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
