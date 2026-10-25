import re
from typing import Any

import pytest
from pydantic import ValidationError

from skillgraph.domain import (
    LearnerProfile,
    Role,
    RoleRequirement,
    Skill,
    SkillGraph,
    check_learner_profile,
)

SECTOR = {"id": "S1", "name": "ICT"}
OTHER_SECTOR = {"id": "S2", "name": "Healthcare"}
TRACK = {"id": "T1", "name": "Data", "sector_id": "S1"}
SKILL = {"id": "K1", "name": "Python"}
OTHER_SKILL = {"id": "K2", "name": "Machine Learning"}
ROLE = {"id": "R1", "name": "Data Scientist", "sector_id": "S1", "track_id": "T1"}
COURSE = {"id": "C1", "name": "Python Basics", "provider": "NUS-ISS", "duration_hours": 40}


def make_graph(**overrides: Any) -> SkillGraph:
    fields: dict[str, Any] = {
        "sectors": [SECTOR, OTHER_SECTOR],
        "tracks": [TRACK],
        "skills": [SKILL, OTHER_SKILL],
        "roles": [ROLE],
        "courses": [COURSE],
        "track_skills": [{"track_id": "T1", "skill_id": "K1"}],
        "role_requirements": [{"role_id": "R1", "skill_id": "K2", "proficiency_level": 4}],
        "prerequisites": [{"prerequisite_id": "K1", "skill_id": "K2"}],
        "course_skills": [{"course_id": "C1", "skill_id": "K1"}],
    }
    fields.update(overrides)
    return SkillGraph.model_validate(fields)


def test_accepts_a_consistent_graph() -> None:
    graph = make_graph()

    assert len(graph.prerequisites) == 1


def test_prerequisite_note_is_optional() -> None:
    graph = make_graph()

    assert graph.prerequisites[0].note is None


def test_rejects_a_course_without_hours() -> None:
    with pytest.raises(ValidationError, match="greater than 0"):
        make_graph(courses=[{**COURSE, "duration_hours": 0}])


def test_accepts_documented_values_that_the_sample_lacks() -> None:
    role = Role(id="R2", name="Analyst", sector_id="S1", seniority="Junior", economy="Care")

    assert role.seniority == "Junior"


def test_accepts_records_with_only_the_fields_the_framework_has() -> None:
    skill = Skill(id="ACC-CRP", name="Accounting Standards")
    role = Role(id="FS-001", name="Finance Manager", sector_id="S1")

    assert skill.difficulty is None
    assert role.track_id is None


@pytest.mark.parametrize("level", [1, 6, "Basic", "Advanced"])
def test_accepts_framework_proficiency_levels(level: int | str) -> None:
    requirement = RoleRequirement.model_validate(
        {"role_id": "R1", "skill_id": "K1", "proficiency_level": level}
    )

    assert requirement.proficiency_level == level


@pytest.mark.parametrize("level", [0, 7, "Expert"])
def test_rejects_unknown_proficiency_levels(level: int | str) -> None:
    with pytest.raises(ValidationError):
        RoleRequirement.model_validate(
            {"role_id": "R1", "skill_id": "K1", "proficiency_level": level}
        )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"sectors": [SECTOR, SECTOR]}, "duplicate IDs: ['S1']"),
        (
            {"tracks": [{"id": "T1", "name": "Data", "sector_id": "S9"}]},
            "track sector refers to unknown IDs: ['S9']",
        ),
        (
            {"roles": [{**ROLE, "sector_id": "S9", "track_id": None}]},
            "role sector refers to unknown IDs: ['S9']",
        ),
        ({"roles": [{**ROLE, "track_id": "T9"}]}, "role track refers to unknown IDs: ['T9']"),
        ({"roles": [{**ROLE, "sector_id": "S2"}]}, "role R1 has track T1 of another sector"),
        (
            {"track_skills": [{"track_id": "T9", "skill_id": "K1"}]},
            "track_skills track refers to unknown IDs: ['T9']",
        ),
        (
            {"track_skills": [{"track_id": "T1", "skill_id": "K9"}]},
            "track_skills skill refers to unknown IDs: ['K9']",
        ),
        (
            {"role_requirements": [{"role_id": "R9", "skill_id": "K1"}]},
            "role_requirements role refers to unknown IDs: ['R9']",
        ),
        (
            {"role_requirements": [{"role_id": "R1", "skill_id": "K9"}]},
            "role_requirements skill refers to unknown IDs: ['K9']",
        ),
        (
            {"prerequisites": [{"prerequisite_id": "K9", "skill_id": "K1"}]},
            "prerequisites prerequisite refers to unknown IDs: ['K9']",
        ),
        (
            {"prerequisites": [{"prerequisite_id": "K1", "skill_id": "K9"}]},
            "prerequisites skill refers to unknown IDs: ['K9']",
        ),
        (
            {"course_skills": [{"course_id": "C9", "skill_id": "K1"}]},
            "course_skills course refers to unknown IDs: ['C9']",
        ),
        (
            {"course_skills": [{"course_id": "C1", "skill_id": "K9"}]},
            "course_skills skill refers to unknown IDs: ['K9']",
        ),
        (
            {"track_skills": [{"track_id": "T1", "skill_id": "K1"}] * 2},
            "duplicate track_skills pairs",
        ),
        (
            {"role_requirements": [{"role_id": "R1", "skill_id": "K1"}] * 2},
            "duplicate role_requirements pairs",
        ),
        (
            {"prerequisites": [{"prerequisite_id": "K1", "skill_id": "K2"}] * 2},
            "duplicate prerequisites pairs",
        ),
        (
            {"course_skills": [{"course_id": "C1", "skill_id": "K1"}] * 2},
            "duplicate course_skills pairs",
        ),
        (
            {"prerequisites": [{"prerequisite_id": "K1", "skill_id": "K1"}]},
            "skills are their own prerequisite: ['K1']",
        ),
    ],
)
def test_rejects_an_inconsistent_graph(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        make_graph(**overrides)


@pytest.mark.parametrize(
    ("skill_ids", "target_role_id", "message"),
    [
        (("K9",), "R1", "P1 skill refers to unknown IDs: ['K9']"),
        (("K1",), "R9", "P1 target role refers to unknown IDs: ['R9']"),
    ],
)
def test_rejects_a_profile_that_the_graph_cannot_resolve(
    skill_ids: tuple[str, ...], target_role_id: str, message: str
) -> None:
    profile = LearnerProfile(
        id="P1", name="Alex", skill_ids=skill_ids, target_role_id=target_role_id
    )

    with pytest.raises(ValueError, match=re.escape(message)):
        check_learner_profile(profile, make_graph())
