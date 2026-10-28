import pytest
from neo4j import Driver

from skillgraph.database.fetch import (
    GraphNode,
    GraphRelationship,
    fetch_catalogue_names,
    fetch_courses,
    fetch_economy_evidence,
    fetch_entity_names,
    fetch_graph_elements,
    fetch_names,
    fetch_prerequisites,
    fetch_role_demand,
    fetch_role_requirements,
    fetch_skills,
)
from skillgraph.database.ingest import write_graph
from skillgraph.domain import (
    Course,
    Prerequisite,
    Role,
    RoleDemand,
    RoleRequirement,
    Skill,
    SkillGraph,
)

pytestmark = pytest.mark.neo4j

# A prerequisite chain K0 -> K1 -> K2, where K1 also comes before K3.
GRAPH = SkillGraph.model_validate(
    {
        "sectors": [
            {"id": "S1", "name": "ICT", "economy": "Digital"},
            {"id": "S2", "name": "Healthcare", "economy": "Care"},
        ],
        "tracks": [
            {"id": "T1", "name": "Data", "sector_id": "S1"},
            {"id": "T2", "name": "Health Informatics", "sector_id": "S2"},
        ],
        "skills": [
            {"id": "K0", "name": "Python", "economy": "Digital"},
            {
                "id": "K1",
                "name": "Data Analytics",
                "economy": "Digital",
                "difficulty": "Foundation",
            },
            {"id": "K2", "name": "Machine Learning", "economy": "Digital"},
            {"id": "K3", "name": "Patient Data Analytics", "economy": "Care"},
        ],
        "roles": [
            {"id": "R1", "name": "Data Scientist", "sector_id": "S1", "economy": "Digital"},
            {"id": "R2", "name": "Health Data Analyst", "sector_id": "S2", "economy": "Care"},
            {"id": "R3", "name": "Care Coordinator", "sector_id": "S2", "economy": "Care"},
        ],
        "courses": [
            {"id": "C1", "name": "ML with Python", "provider": "NUS", "duration_hours": 40},
            {"id": "C2", "name": "Health Analytics", "provider": "SMU", "duration_hours": 20},
        ],
        "track_skills": [
            {"track_id": "T1", "skill_id": "K0"},
            {"track_id": "T2", "skill_id": "K1"},
        ],
        "role_requirements": [
            {"role_id": "R1", "skill_id": "K2", "proficiency_level": 3},
            {"role_id": "R2", "skill_id": "K1"},
        ],
        "prerequisites": [
            {"prerequisite_id": "K0", "skill_id": "K1", "strength": "soft"},
            {"prerequisite_id": "K1", "skill_id": "K2", "note": "needed first"},
            {"prerequisite_id": "K1", "skill_id": "K3"},
        ],
        "course_skills": [
            {"course_id": "C1", "skill_id": "K0"},
            {"course_id": "C1", "skill_id": "K2"},
            {"course_id": "C2", "skill_id": "K3"},
        ],
    }
)


@pytest.fixture
def database(empty_database: Driver) -> Driver:
    write_graph(empty_database, GRAPH)
    return empty_database


def test_fetches_role_requirements_with_their_level(database: Driver) -> None:
    assert fetch_role_requirements(database, "R1") == [
        RoleRequirement(role_id="R1", skill_id="K2", proficiency_level=3)
    ]


def test_role_requirements_come_in_skill_name_order(empty_database: Driver) -> None:
    graph = SkillGraph.model_validate(
        {
            "sectors": [{"id": "S1", "name": "ICT"}],
            "skills": [
                {"id": "K1", "name": "Statistics"},
                {"id": "K2", "name": "Python"},
                {"id": "K3", "name": "Machine Learning"},
            ],
            "roles": [{"id": "R1", "name": "Data Scientist", "sector_id": "S1"}],
            "role_requirements": [
                {"role_id": "R1", "skill_id": "K1"},
                {"role_id": "R1", "skill_id": "K2"},
                {"role_id": "R1", "skill_id": "K3"},
            ],
            "tracks": [],
            "courses": [],
            "track_skills": [],
            "prerequisites": [],
            "course_skills": [],
        }
    )
    write_graph(empty_database, graph)

    requirements = fetch_role_requirements(empty_database, "R1")

    assert [requirement.skill_id for requirement in requirements] == ["K3", "K2", "K1"]


def test_role_without_requirements_has_none(database: Driver) -> None:
    assert fetch_role_requirements(database, "R3") == []


def test_unknown_role_fails(database: Driver) -> None:
    with pytest.raises(LookupError, match="R9"):
        fetch_role_requirements(database, "R9")


def test_fetches_skills_with_their_attributes(database: Driver) -> None:
    skills = fetch_skills(database, ["K1"])

    assert skills == [
        Skill(id="K1", name="Data Analytics", economy="Digital", difficulty="Foundation")
    ]


def test_fetches_the_roles_that_require_each_skill(database: Driver) -> None:
    assert fetch_role_demand(database, ["K1", "K2", "K3"]) == RoleDemand(
        {"K1": frozenset({"R2"}), "K2": frozenset({"R1"}), "K3": frozenset()}, total_roles=3
    )


def test_fetches_what_ties_one_economy_to_another(database: Driver) -> None:
    evidence = fetch_economy_evidence(database, "Digital", "Care")

    assert sorted(digital_skill.id for digital_skill in evidence.source_skills) == [
        "K0",
        "K1",
        "K2",
    ]
    assert evidence.target_role_count == 2
    assert evidence.target_role_ids_by_skill == {"K1": frozenset({"R2"})}
    assert evidence.target_track_ids_by_skill == {"K1": frozenset({"T2"})}
    assert evidence.target_skill_ids_by_skill == {"K1": frozenset({"K3"})}


def test_same_source_and_target_economy_fails(database: Driver) -> None:
    with pytest.raises(ValueError, match="Digital"):
        fetch_economy_evidence(database, "Digital", "Digital")


def test_economy_without_sectors_has_no_target_roles(database: Driver) -> None:
    assert fetch_economy_evidence(database, "Digital", "Green").target_role_count == 0


def test_fetches_the_names_of_entities_of_every_label(database: Driver) -> None:
    names = fetch_names(database, ["S1", "T2", "K0", "R1", "C1"])

    assert names == {
        "S1": "ICT",
        "T2": "Health Informatics",
        "K0": "Python",
        "R1": "Data Scientist",
        "C1": "ML with Python",
    }


def test_fetches_the_names_of_every_role_and_skill(database: Driver) -> None:
    names_by_kind = fetch_entity_names(database)

    assert names_by_kind["role"] == {
        "R1": "Data Scientist",
        "R2": "Health Data Analyst",
        "R3": "Care Coordinator",
    }
    assert names_by_kind["skill"].keys() == {"K0", "K1", "K2", "K3"}


def test_graph_elements_hold_every_node_and_relationship(database: Driver) -> None:
    nodes, relationships = fetch_graph_elements(database)

    assert len(nodes) == 13
    skill = GraphNode(
        "Skill", "K1", "Data Analytics", {"economy": "Digital", "difficulty": "Foundation"}
    )
    assert skill in nodes
    prerequisite = GraphRelationship("PREREQUISITE_OF", "K0", "K1", {"strength": "soft"})
    assert prerequisite in relationships
    assert {relationship.relationship_type for relationship in relationships} == {
        "HAS",
        "CONTAINS",
        "REQUIRED_BY",
        "PREREQUISITE_OF",
        "TEACHES",
        "IN_SECTOR",
    }


def test_catalogue_names_cover_roles_skills_courses_and_tracks(database: Driver) -> None:
    names = fetch_catalogue_names(database)

    assert {"Data Scientist", "Python", "ML with Python", "Health Informatics"} <= names
    assert "ICT" not in names


def test_role_title_of_several_sectors_gets_its_sector(empty_database: Driver) -> None:
    other_data_scientist = Role(id="R4", name="Data Scientist", sector_id="S2")
    write_graph(
        empty_database, GRAPH.model_copy(update={"roles": (*GRAPH.roles, other_data_scientist)})
    )

    names = fetch_entity_names(empty_database)["role"]

    assert names["R1"] == "Data Scientist (ICT)"
    assert names["R4"] == "Data Scientist (Healthcare)"
    assert names["R2"] == "Health Data Analyst"


def test_role_demand_of_an_unknown_skill_fails(database: Driver) -> None:
    with pytest.raises(LookupError, match="K9"):
        fetch_role_demand(database, ["K1", "K9"])


def test_unknown_skill_fails(database: Driver) -> None:
    with pytest.raises(LookupError, match="K9"):
        fetch_skills(database, ["K1", "K9"])


@pytest.mark.parametrize(
    ("skill_ids", "expected_pairs"),
    [
        (["K2"], [("K0", "K1"), ("K1", "K2")]),
        # K2 and K3 share the ancestors K0 and K1; each edge must still come once.
        (["K2", "K3"], [("K0", "K1"), ("K1", "K2"), ("K1", "K3")]),
        (["K0"], []),
    ],
)
def test_fetches_each_prerequisite_on_the_chains_once(
    database: Driver, skill_ids: list[str], expected_pairs: list[tuple[str, str]]
) -> None:
    prerequisites = fetch_prerequisites(database, skill_ids)

    assert sorted((edge.prerequisite_id, edge.skill_id) for edge in prerequisites) == expected_pairs


def test_prerequisites_keep_their_strength_and_note(database: Driver) -> None:
    prerequisites = sorted(fetch_prerequisites(database, ["K2"]), key=lambda edge: edge.skill_id)

    assert prerequisites == [
        Prerequisite(prerequisite_id="K0", skill_id="K1", strength="soft"),
        Prerequisite(prerequisite_id="K1", skill_id="K2", note="needed first"),
    ]


def test_course_comes_with_every_skill_it_teaches(database: Driver) -> None:
    course = Course(id="C1", name="ML with Python", provider="NUS", duration_hours=40)

    # Both skills lead to C1; the course must still come once.
    assert fetch_courses(database, ["K0", "K2"]) == [(course, frozenset({"K0", "K2"}))]
