import pytest
from neo4j import Driver

from skillgraph.queries.reports import (
    CourseReport,
    GapReport,
    PathReport,
    RoleReport,
    TransferReport,
)
from skillgraph.questions.request import (
    CourseSuggestionRequest,
    GapAnalysisRequest,
    LearningPathRequest,
    RoleSkillsRequest,
    TransferabilityRequest,
    run_request,
)

pytestmark = pytest.mark.neo4j

DATA_SCIENTIST = "ROL-01"
HEALTH_DATA_ANALYST = "ROL-13"
SUSTAINABILITY_CONSULTANT = "ROL-16"
PYTHON = "SKL-01"
MACHINE_LEARNING = "SKL-04"


def test_role_skills_request_lists_the_skills_of_the_role(sample_database: Driver) -> None:
    [report] = run_request(sample_database, RoleSkillsRequest(role_id=DATA_SCIENTIST))

    assert isinstance(report, RoleReport)
    assert report.names[DATA_SCIENTIST] == "Data Scientist"


def test_learning_path_request_plans_the_path(sample_database: Driver) -> None:
    request = LearningPathRequest(skill_ids=(PYTHON,), role_id=DATA_SCIENTIST)

    [report] = run_request(sample_database, request)

    assert isinstance(report, PathReport)
    assert PYTHON not in {step.skill_id for step in report.path.steps}


def test_current_role_gives_its_skills_to_the_learning_path(sample_database: Driver) -> None:
    request = LearningPathRequest(
        skill_ids=(), current_role_id=HEALTH_DATA_ANALYST, role_id=SUSTAINABILITY_CONSULTANT
    )

    [report] = run_request(sample_database, request)

    assert isinstance(report, PathReport)
    step_names = {report.names[step.skill_id] for step in report.path.steps}
    assert "Data Analytics" not in step_names
    assert "Sustainability Management" in step_names


def test_current_role_gives_its_skills_to_the_gap_analysis(sample_database: Driver) -> None:
    request = GapAnalysisRequest(
        skill_ids=(), current_role_id=HEALTH_DATA_ANALYST, role_id=SUSTAINABILITY_CONSULTANT
    )

    [report] = run_request(sample_database, request)

    assert isinstance(report, GapReport)
    gap_names = {report.names[gap.skill_id] for gap in report.analysis.gaps}
    assert "Data Analytics" not in gap_names
    assert "Sustainability Management" in gap_names


def test_course_suggestion_request_lists_the_courses(sample_database: Driver) -> None:
    request = CourseSuggestionRequest(skill_id=MACHINE_LEARNING)

    [report] = run_request(sample_database, request)

    assert isinstance(report, CourseReport)
    assert [course.name for course in report.courses] == ["Machine Learning Fundamentals"]


def test_each_direction_gets_its_own_transfer_report(sample_database: Driver) -> None:
    request = TransferabilityRequest(directions=(("Digital", "Green"), ("Green", "Digital")))

    reports = run_request(sample_database, request)

    assert len(reports) == 2
    assert all(isinstance(report, TransferReport) for report in reports)
