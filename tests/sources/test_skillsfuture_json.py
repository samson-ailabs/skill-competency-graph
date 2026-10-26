import copy
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from skillgraph.domain import PrerequisiteStrength
from skillgraph.sources.skillsfuture_json import (
    SkillsFutureFile,
    build_graph,
    build_learner_profiles,
    load_file,
)

MINIMAL: dict[str, Any] = {
    "metadata": {},
    "sectors": [{"id": "SEC-01", "name": "ICT", "economy": "Digital", "description": "Tech."}],
    "skill_tracks": [
        {"id": "TRK-01", "name": "Data & AI", "sector_id": "SEC-01", "description": "Data."}
    ],
    "skills": [
        {
            "id": "SKL-01",
            "name": "Python",
            "track_ids": ["TRK-01"],
            "difficulty": "Foundation",
            "economy": "Digital",
            "transferability": "High",
            "sdfe_priority": True,
        },
        {
            "id": "SKL-02",
            "name": "Machine Learning",
            "track_ids": ["TRK-01"],
            "difficulty": "Intermediate",
            "economy": "Digital",
            "transferability": "Medium",
            "sdfe_priority": False,
        },
    ],
    "job_roles": [
        {
            "id": "ROL-01",
            "name": "Data Scientist",
            "sector_id": "SEC-01",
            "seniority": "Mid",
            "economy": "Digital",
        }
    ],
    "courses": [
        {
            "id": "CRS-01",
            "name": "Python Basics",
            "provider": "NUS-ISS",
            "duration_hours": 40,
            "skill_ids": ["SKL-01"],
            "difficulty": "Foundation",
            "sfc_funded": True,
        }
    ],
    "edges": {
        "sector_has_track": [{"source": "SEC-01", "target": "TRK-01"}],
        "skill_required_by_role": [{"source": "SKL-01", "target": "ROL-01"}],
        "skill_prerequisite_of": [
            {"source": "SKL-01", "target": "SKL-02", "note": "Python is prerequisite for ML"}
        ],
    },
    "sample_learner_profiles": [
        {
            "id": "LP-01",
            "name": "Alex",
            "description": "Switcher.",
            "current_skills": ["SKL-01"],
            "target_role": "ROL-01",
            "note": "Needs ML.",
        }
    ],
    "sample_queries": ["What skills does a Data Scientist need?"],
}


def with_change(path: tuple[str | int, ...], value: object) -> dict[str, Any]:
    raw = copy.deepcopy(MINIMAL)
    parent: Any = raw
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    return raw


def test_builds_the_provided_dataset(dataset_path: Path) -> None:
    file = load_file(dataset_path)
    graph = build_graph(file)
    profiles = build_learner_profiles(file, graph)

    assert len(graph.sectors) == 8
    assert len(graph.tracks) == 12
    assert len(graph.skills) == 52
    assert len(graph.roles) == 18
    assert len(graph.courses) == 30
    assert len(graph.role_requirements) == 74
    assert len(graph.prerequisites) == 30
    assert len(graph.track_skills) == 66
    assert len(graph.course_skills) == 55
    assert len(profiles) == 3
    assert len(file.sample_queries) == 5


def test_maps_source_fields_to_domain_fields() -> None:
    graph = build_graph(SkillsFutureFile.model_validate(MINIMAL))

    assert graph.sectors[0].description == "Tech."
    assert graph.tracks[0].description == "Data."
    assert graph.skills[0].transferability == "High"
    assert graph.skills[0].is_sdfe_priority is True
    assert graph.roles[0].seniority == "Mid"
    assert graph.courses[0].difficulty == "Foundation"
    assert graph.courses[0].is_sfc_funded is True
    assert graph.roles[0].track_id is None
    assert (graph.role_requirements[0].role_id, graph.role_requirements[0].skill_id) == (
        "ROL-01",
        "SKL-01",
    )


def test_keeps_the_direction_of_prerequisites() -> None:
    graph = build_graph(SkillsFutureFile.model_validate(MINIMAL))

    prerequisite = graph.prerequisites[0]
    assert (prerequisite.prerequisite_id, prerequisite.skill_id) == ("SKL-01", "SKL-02")
    assert prerequisite.note == "Python is prerequisite for ML"


@pytest.mark.parametrize(
    ("note", "strength"),
    [
        ("Python is prerequisite for ML", "hard"),
        ("Containers prerequisite for Cloud Architecture", "hard"),
        ("SQL supports Data Analytics", "soft"),
        ("GenAI understanding helps with Prompt Engineering", "soft"),
    ],
)
def test_reads_prerequisite_strength_from_the_note(
    note: str, strength: PrerequisiteStrength
) -> None:
    raw = with_change(("edges", "skill_prerequisite_of", 0, "note"), note)

    graph = build_graph(SkillsFutureFile.model_validate(raw))

    assert graph.prerequisites[0].strength == strength


def test_turns_embedded_ids_into_relation_records() -> None:
    graph = build_graph(SkillsFutureFile.model_validate(MINIMAL))

    assert [(link.track_id, link.skill_id) for link in graph.track_skills] == [
        ("TRK-01", "SKL-01"),
        ("TRK-01", "SKL-02"),
    ]
    assert [(link.course_id, link.skill_id) for link in graph.course_skills] == [
        ("CRS-01", "SKL-01")
    ]


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("sectors", 0, "headcount"), 5, "Extra inputs are not permitted"),
        (("job_roles", 0, "id"), "ROLE-1", "pattern"),
        (("skills", 0, "difficulty"), "Expert", "difficulty"),
    ],
)
def test_rejects_a_file_with_the_wrong_shape(
    path: tuple[str | int, ...], value: object, message: str
) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        SkillsFutureFile.model_validate(with_change(path, value))


def test_rejects_an_edge_to_a_missing_skill() -> None:
    file = SkillsFutureFile.model_validate(
        with_change(("edges", "skill_required_by_role", 0, "source"), "SKL-99")
    )

    with pytest.raises(ValidationError, match=re.escape("unknown IDs: ['SKL-99']")):
        build_graph(file)


def test_rejects_tracks_and_edges_that_disagree_on_the_sector() -> None:
    file = SkillsFutureFile.model_validate(
        with_change(("edges", "sector_has_track", 0, "source"), "SEC-02")
    )

    with pytest.raises(ValueError, match="disagree"):
        build_graph(file)


def test_rejects_a_profile_with_an_unknown_skill() -> None:
    file = SkillsFutureFile.model_validate(
        with_change(("sample_learner_profiles", 0, "current_skills"), ["SKL-99"])
    )

    with pytest.raises(ValueError, match=re.escape("LP-01 skill refers to unknown IDs")):
        build_learner_profiles(file, build_graph(file))
