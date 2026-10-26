from collections.abc import Callable
from typing import Any

import pytest

from skillgraph.audit import (
    AbsentCount,
    build_audit_report,
    count_absent_attributes,
    count_records,
    count_requirement_economies,
    find_cross_economy_prerequisites,
    find_cross_economy_requirements,
    find_cross_economy_track_skills,
    find_difficulty_inversions,
    find_prerequisite_cycle,
    find_prerequisites_outside_role,
    find_roles_without_requirements,
    find_skills_without_course,
    find_skills_without_role,
    find_skills_without_track,
    find_soft_prerequisites,
    render_report,
)
from skillgraph.domain import Skill, SkillGraph


def make_graph(**overrides: Any) -> SkillGraph:
    fields: dict[str, Any] = {
        "sectors": [
            {"id": "S1", "name": "ICT", "economy": "Digital"},
            {"id": "S2", "name": "Healthcare", "economy": "Care"},
        ],
        "tracks": [{"id": "T2", "name": "Health Informatics", "sector_id": "S2"}],
        "skills": [
            {"id": "K1", "name": "Data Analytics", "economy": "Digital"},
            {"id": "K2", "name": "Patient Data Analytics", "economy": "Care"},
            {"id": "K3", "name": "Blockchain", "economy": "Digital"},
        ],
        "roles": [
            {"id": "R2", "name": "Health Data Analyst", "sector_id": "S2", "economy": "Care"}
        ],
        "courses": [{"id": "C1", "name": "Analytics", "provider": "SMU", "duration_hours": 40}],
        "track_skills": [{"track_id": "T2", "skill_id": "K1"}],
        "role_requirements": [
            {"role_id": "R2", "skill_id": "K1"},
            {"role_id": "R2", "skill_id": "K2"},
        ],
        "prerequisites": [
            {
                "prerequisite_id": "K1",
                "skill_id": "K2",
                "strength": "soft",
                "note": "Data Analytics supports Patient DA",
            }
        ],
        "course_skills": [{"course_id": "C1", "skill_id": "K1"}],
    }
    fields.update(overrides)
    return SkillGraph.model_validate(fields)


def test_counts_every_record_type() -> None:
    counts = count_records(make_graph())

    assert counts["skills"] == 3
    assert counts["role_requirements"] == 2


def test_counts_absent_optional_attributes() -> None:
    absences = count_absent_attributes(make_graph())

    assert absences["skills.economy"] == AbsentCount(absent=0, total=3)
    assert absences["skills.difficulty"] == AbsentCount(absent=3, total=3)
    assert absences["roles.track_id"] == AbsentCount(absent=1, total=1)
    assert "skills.name" not in absences


@pytest.mark.parametrize(
    ("find", "expected_ids"),
    [
        (find_skills_without_track, ["K2", "K3"]),
        (find_skills_without_role, ["K3"]),
        (find_skills_without_course, ["K2", "K3"]),
    ],
)
def test_finds_skills_without_a_relation(
    find: Callable[[SkillGraph], list[Skill]], expected_ids: list[str]
) -> None:
    assert [skill.id for skill in find(make_graph())] == expected_ids


def test_finds_no_role_without_requirements_when_all_have_some() -> None:
    assert find_roles_without_requirements(make_graph()) == []


def test_finds_a_role_that_requires_no_skill() -> None:
    graph = make_graph(role_requirements=[])

    assert [role.id for role in find_roles_without_requirements(graph)] == ["R2"]


def test_finds_a_prerequisite_harder_than_its_skill() -> None:
    graph = make_graph(
        skills=[
            {"id": "K1", "name": "Generative AI", "difficulty": "Intermediate"},
            {"id": "K2", "name": "Prompt Engineering", "difficulty": "Foundation"},
            {"id": "K3", "name": "Blockchain"},
        ],
        prerequisites=[
            {"prerequisite_id": "K1", "skill_id": "K2"},
            {"prerequisite_id": "K2", "skill_id": "K3"},
        ],
    )

    inversions = find_difficulty_inversions(graph)

    assert [(pair.prerequisite.id, pair.skill.id) for pair in inversions] == [("K1", "K2")]


def test_finds_prerequisites_that_a_role_does_not_list() -> None:
    graph = make_graph(
        role_requirements=[{"role_id": "R2", "skill_id": "K3"}],
        prerequisites=[
            {"prerequisite_id": "K1", "skill_id": "K2"},
            {"prerequisite_id": "K2", "skill_id": "K3"},
        ],
    )

    findings = find_prerequisites_outside_role(graph)

    [finding] = findings
    assert finding.role.id == "R2"
    assert [skill.id for skill in finding.skills] == ["K1", "K2"]


def test_does_not_report_a_soft_prerequisite_outside_the_role() -> None:
    graph = make_graph(
        role_requirements=[{"role_id": "R2", "skill_id": "K3"}],
        prerequisites=[{"prerequisite_id": "K1", "skill_id": "K3", "strength": "soft"}],
    )

    assert find_prerequisites_outside_role(graph) == []


def test_does_not_report_a_prerequisite_that_the_role_lists() -> None:
    assert find_prerequisites_outside_role(make_graph()) == []


def test_reports_no_cycle_in_an_acyclic_graph() -> None:
    assert find_prerequisite_cycle(make_graph()) is None


def test_finds_a_prerequisite_cycle() -> None:
    graph = make_graph(
        prerequisites=[
            {"prerequisite_id": "K1", "skill_id": "K2"},
            {"prerequisite_id": "K2", "skill_id": "K3"},
            {"prerequisite_id": "K3", "skill_id": "K1"},
        ]
    )

    cycle = find_prerequisite_cycle(graph)

    assert cycle is not None
    assert set(cycle) == {"K1", "K2", "K3"}


def test_counts_requirements_by_economy() -> None:
    links = count_requirement_economies(make_graph())

    assert [(link.skill_economy, link.role_economy, link.count) for link in links] == [
        ("Care", "Care", 1),
        ("Digital", "Care", 1),
    ]


def test_finds_roles_that_require_a_skill_of_another_economy() -> None:
    requirements = find_cross_economy_requirements(make_graph())

    assert [(link.skill.id, link.role.id) for link in requirements] == [("K1", "R2")]


def test_finds_tracks_that_contain_a_skill_of_another_economy() -> None:
    track_skills = find_cross_economy_track_skills(make_graph())

    assert [(link.track.id, link.skill.id) for link in track_skills] == [("T2", "K1")]


def test_finds_prerequisites_across_economies() -> None:
    prerequisites = find_cross_economy_prerequisites(make_graph())

    assert [(pair.prerequisite.id, pair.skill.id) for pair in prerequisites] == [("K1", "K2")]


def test_ignores_economies_that_a_source_does_not_give() -> None:
    graph = make_graph(
        skills=[{"id": "K1", "name": "A"}, {"id": "K2", "name": "B"}, {"id": "K3", "name": "C"}]
    )

    assert count_requirement_economies(graph) == []
    assert find_cross_economy_requirements(graph) == []
    assert find_cross_economy_track_skills(graph) == []
    assert find_cross_economy_prerequisites(graph) == []


def test_finds_soft_prerequisites() -> None:
    edges = find_soft_prerequisites(make_graph())

    assert [edge.note for edge in edges] == ["Data Analytics supports Patient DA"]


def test_report_names_the_gaps() -> None:
    report = render_report(build_audit_report(make_graph()))

    assert "Skills that no role requires (1): Blockchain" in report
    assert "Health Data Analyst (Care) requires Data Analytics (Digital)" in report
